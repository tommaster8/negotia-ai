"""Supplier memory stored in Graphiti (Rasmussen et al. 2025), on an embedded Kuzu graph.

Same interface as memory.SupplierMemory, so the council does not know which one it reads.
Suppliers and categories are entity nodes, every fact is an edge between a supplier and a
category with valid_at / invalid_at, and every negotiation is an episode the facts point to.

It runs free and offline:
  - Kuzu is an embedded database (a folder on disk, or in memory), no server.
  - Facts are written in code from the structured negotiation result, never by an LLM.
    Graphiti's LLM client is replaced with one that refuses to run, so a code path that
    would call a model fails loudly instead of spending money.
  - The embedder is a local hashing embedder (word buckets, not a semantic model). Search
    still combines it with Graphiti's keyword (BM25) search. A real embedder (Voyage,
    OpenAI) can replace it later.
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import os
import threading
import warnings
from datetime import datetime, timedelta, timezone
from typing import List, Optional

os.environ.setdefault("GRAPHITI_TELEMETRY_ENABLED", "false")  # no usage data leaves this machine

from graphiti_core import Graphiti  # noqa: E402
from graphiti_core.cross_encoder.client import CrossEncoderClient  # noqa: E402
from graphiti_core.driver.driver import GraphProvider  # noqa: E402
from graphiti_core.edges import EntityEdge  # noqa: E402
from graphiti_core.embedder.client import EmbedderClient  # noqa: E402
from graphiti_core.errors import EdgeNotFoundError, GroupsEdgesNotFoundError  # noqa: E402
from graphiti_core.graph_queries import get_fulltext_indices  # noqa: E402
from graphiti_core.llm_client.client import LLMClient  # noqa: E402
from graphiti_core.nodes import EntityNode, EpisodeType, EpisodicNode  # noqa: E402

from .memory import SINGLE_VALUED, Episode, Fact, SupplierMemory  # noqa: E402

with warnings.catch_warnings():
    warnings.simplefilter("ignore")  # Kuzu backend deprecation notice
    from graphiti_core.driver.kuzu_driver import KuzuDriver  # noqa: E402

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)  # simulated time t is EPOCH + t days
DIM = 64


class HashEmbedder(EmbedderClient):
    """Free, local word-bucket vectors. Good enough to rank facts that share words."""

    async def create(self, input_data) -> list[float]:
        v = [0.0] * DIM
        for w in str(input_data).lower().split():
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    async def create_batch(self, input_data_list: list[str]) -> list[list[float]]:
        return [await self.create(x) for x in input_data_list]


class NoReranker(CrossEncoderClient):
    async def rank(self, query: str, passages: list[str]) -> list[tuple[str, float]]:
        return [(p, 0.0) for p in passages]


class NoLLM(LLMClient):
    """Graphiti requires an LLM client; this one refuses, so nothing here can spend money."""

    def __init__(self):
        super().__init__(None)

    async def _generate_response(self, *args, **kwargs):
        raise RuntimeError("the Graphiti memory is configured without a language model")


def _t(dt: Optional[datetime]) -> Optional[int]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (dt - EPOCH).days


class GraphitiMemory(SupplierMemory):
    """path: a Kuzu database folder to keep the graph between runs, or ':memory:'."""

    def __init__(self, path: str = ":memory:", group: str = "negotia"):
        self.group = group
        self.clock = 0
        self._loop = asyncio.new_event_loop()
        self._lock = threading.Lock()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            driver = KuzuDriver(db=path)
        self.g = Graphiti(graph_driver=driver, llm_client=NoLLM(), embedder=HashEmbedder(),
                          cross_encoder=NoReranker())
        self._run(self._setup())

    def _run(self, coro):
        with self._lock:
            return self._loop.run_until_complete(coro)

    async def _setup(self) -> None:
        for q in get_fulltext_indices(GraphProvider.KUZU):
            try:
                await self.g.driver.execute_query(q)
            except Exception:  # index already exists in a reopened database
                pass
        try:
            edges = await EntityEdge.get_by_group_ids(self.g.driver, [self.group])
        except GroupsEdgesNotFoundError:
            edges = []
        self._n = len(edges)
        self._episodes = 0
        if edges:
            self.clock = max(_t(e.valid_at) or 0 for e in edges) + 1

    def close(self) -> None:
        self._run(self.g.close())
        self._loop.close()

    # --- nodes ------------------------------------------------------------------
    async def _node(self, uuid: str, name: str, label: str) -> EntityNode:
        try:
            return await EntityNode.get_by_uuid(self.g.driver, uuid)
        except Exception:
            node = EntityNode(uuid=uuid, name=name, group_id=self.group, labels=[label], created_at=EPOCH)
            await node.generate_name_embedding(self.g.embedder)
            await node.save(self.g.driver)
            return node

    @staticmethod
    def _sup(sid: str) -> str:
        return f"supplier-{sid}"

    @staticmethod
    def _cat(cat: str) -> str:
        return f"category-{cat}"

    def _fact(self, e: EntityEdge) -> Fact:
        a = e.attributes or {}
        return Fact(e.uuid, a.get("supplier_id", ""), e.name, a.get("value"), a.get("text", e.fact),
                    a.get("category", ""), (e.episodes or [""])[0], _t(e.valid_at), _t(e.invalid_at))

    # --- SupplierMemory interface -----------------------------------------------
    def get(self, fact_id: str) -> Optional[Fact]:
        async def go():
            try:
                e = await EntityEdge.get_by_uuid(self.g.driver, fact_id)
            except EdgeNotFoundError:
                return None
            return self._fact(e) if e.group_id == self.group else None
        return self._run(go())

    def add_episode(self, name: str, body: str) -> Episode:
        self._episodes += 1
        ep = Episode(f"E{self.clock}-{self._episodes}", name, self.clock, body)

        async def go():
            when = EPOCH + timedelta(days=self.clock)
            await EpisodicNode(uuid=f"{self.group}-{ep.id}", name=name, group_id=self.group,
                               source=EpisodeType.json, source_description="negotiation result",
                               content=body, valid_at=when, created_at=when).save(self.g.driver)
        self._run(go())
        return ep

    def episode(self, episode_id: str) -> Optional[Episode]:
        """episode_id is what a fact's source holds: the episode node's uuid."""
        async def go():
            try:
                return await EpisodicNode.get_by_uuid(self.g.driver, episode_id)
            except Exception:  # no such episode
                return None
        node = self._run(go())
        return Episode(episode_id, node.name, _t(node.valid_at) or 0, node.content) if node else None

    def add_fact(self, episode: Episode, supplier_id: str, relation: str, value, text: str, category: str) -> Fact:
        when = EPOCH + timedelta(days=episode.time)

        async def go():
            sup = await self._node(self._sup(supplier_id), supplier_id, "Supplier")
            cat = await self._node(self._cat(category), category, "Category")
            if relation in SINGLE_VALUED:
                for old in await EntityEdge.get_by_node_uuid(self.g.driver, sup.uuid):
                    if (old.name == relation and old.invalid_at is None and old.target_node_uuid == cat.uuid
                            and old.group_id == self.group):
                        old.invalid_at = when
                        await old.save(self.g.driver)
            self._n += 1
            edge = EntityEdge(uuid=f"F{self._n}", name=relation, fact=f"{supplier_id} {text}", group_id=self.group,
                              source_node_uuid=sup.uuid, target_node_uuid=cat.uuid,
                              episodes=[f"{self.group}-{episode.id}"], valid_at=when, created_at=when,
                              attributes={"supplier_id": supplier_id, "category": category, "value": value,
                                          "text": text})
            await edge.generate_embedding(self.g.embedder)
            await edge.save(self.g.driver)
            return self._fact(edge)
        return self._run(go())

    def all_facts(self) -> List[Fact]:
        async def go():
            try:
                return await EntityEdge.get_by_group_ids(self.g.driver, [self.group])
            except GroupsEdgesNotFoundError:
                return []
        return sorted((self._fact(e) for e in self._run(go())), key=lambda f: int(f.id[1:]))

    def about(self, supplier_id: str, category: str | None = None, history: bool = False) -> List[Fact]:
        async def go():
            try:
                await EntityNode.get_by_uuid(self.g.driver, self._sup(supplier_id))
            except Exception:
                return []
            return await EntityEdge.get_by_node_uuid(self.g.driver, self._sup(supplier_id))
        facts = [self._fact(e) for e in self._run(go()) if e.group_id == self.group]
        facts = [f for f in facts if history or f.current]
        return sorted(facts, key=lambda f: (f.category != category, -f.valid_at, int(f.id[1:])))

    def search(self, query: str, limit: int = 10, current_only: bool = True) -> List[Fact]:
        """Graphiti's hybrid search (keyword + vector) over all facts."""
        edges = self._run(self.g.search(query, group_ids=[self.group], num_results=limit * 3))
        facts = [self._fact(e) for e in edges]
        return [f for f in facts if f.current or not current_only][:limit]
