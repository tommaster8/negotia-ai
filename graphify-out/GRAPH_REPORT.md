# Graph Report - negotia ai  (2026-12-16)

## Corpus Check
- 95 files · ~56,490 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 5 file(s) not represented in the graph (top: (none) 3, .example 1, .ico 1)

## Summary
- 1183 nodes · 3800 edges · 58 communities (46 shown, 12 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 231 edges (avg confidence: 0.92)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `8ebd7c10`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- graph_memory.py
- suppliers/page.tsx
- test_council.py
- memory/page.tsx
- approvals/page.tsx
- TelegramBot
- models.py
- LiveEngine
- settings/page.tsx
- Offer
- llm.py
- streamlit_app.py
- new-negotiation-dialog.tsx
- server.py
- load_items
- Store
- test_live.py
- SupplierAgent
- experiment.py
- test_packages_model.py
- negotiate_many
- Item
- components.json
- test_negotia.py
- compilerOptions
- conversations.tsx
- post
- item_admin.py
- supplier_admin.py
- dependencies
- package.json
- Negotia: סוכן משא ומתן אוטונומי לפריטי מדף
- dropdown-menu.tsx
- NegotiationResult
- layout.tsx
- test_supplier_admin.py
- LearningBuyer
- pandas
- live.py
- TemplateNarrator
- _build_memory
- test_autonomy.py
- eslint
- progress.tsx
- save_items
- ItemOutcome
- ClaudeNarrator
- scripts
- AppShell
- web/README.md
- explain
- fake_extractor
- install-app.sh
- start.sh
- AGENTS.md

## God Nodes (most connected - your core abstractions)
1. `Offer` - 93 edges
2. `Item` - 76 edges
3. `Turn` - 57 edges
4. `TemplateNarrator` - 52 edges
5. `load_items()` - 48 edges
6. `LiveEngine` - 45 edges
7. `load_rules()` - 44 edges
8. `SuppliersPage()` - 44 edges
9. `ItemsPage()` - 43 edges
10. `load_suppliers()` - 35 edges

## Surprising Connections (you probably didn't know these)
- `איך זה בנוי` --references--> `new_memory()`  [INFERRED]
  README.md → negotia/memory.py
- `deal_offer()` --uses--> `Offer`  [INFERRED]
  api/server.py → negotia/models.py
- `start()` --uses--> `ConfigError`  [INFERRED]
  api/server.py → negotia/live.py
- `discover()` --uses--> `LLMError`  [INFERRED]
  api/server.py → negotia/llm.py
- `test_simulation_messages_never_flagged()` --uses--> `HybridBuyer`  [INFERRED]
  tests/test_critic.py → negotia/buyer.py

## Import Cycles
- None detected.

## Communities (58 total, 12 thin omitted)

### Community 0 - "graph_memory.py"
Cohesion: 0.05
Nodes (14): GraphitiMemory, go(), go(), go(), HashEmbedder, NoLLM, NoReranker, _t() (+6 more)

### Community 1 - "suppliers/page.tsx"
Cohesion: 0.10
Nodes (43): @base-ui/react, lucide-react, react, EMPTY, Field(), FIELDS, Form, ItemsPage() (+35 more)

### Community 2 - "test_council.py"
Cohesion: 0.08
Nodes (27): CouncilBuyer, CouncilMemBuyer, check_plan(), Council, CouncilDecision, Critique, default_plan(), MemberView (+19 more)

### Community 3 - "memory/page.tsx"
Cohesion: 0.08
Nodes (40): class-variance-authority, CATEGORY, Fact, FactRow(), factText(), Graph(), KIND, MemoryData (+32 more)

### Community 4 - "approvals/page.tsx"
Cohesion: 0.10
Nodes (39): next, nextConfig, DraftCard(), act(), Row(), remove(), AttentionForm(), go() (+31 more)

### Community 5 - "TelegramBot"
Cohesion: 0.09
Nodes (13): allowed_chats(), FakeTelegram, telegram_configured(), TelegramBot, TelegramClient, press(), say(), test_approve_button_sends_the_email() (+5 more)

### Community 6 - "models.py"
Cohesion: 0.10
Nodes (11): Fit, fit_beta(), fit_curve(), observations(), predict_ask(), SupplierProfile, curve(), test_abstains_when_it_should() (+3 more)

### Community 7 - "LiveEngine"
Cohesion: 0.10
Nodes (5): ConfigError, LiveEngine, main(), _parse(), offer_from_json()

### Community 8 - "settings/page.tsx"
Cohesion: 0.12
Nodes (30): ApprovalsPage(), FILTERS, NegotiationsPage(), NegotiationsTable(), VsTarget(), NumField(), Settings, SettingsForm() (+22 more)

### Community 9 - "Offer"
Cohesion: 0.14
Nodes (10): HybridBuyer, is_within_limits(), PackageMixin, PlusBuyer, Offer, Turn, SimNarrator, history() (+2 more)

### Community 10 - "llm.py"
Cohesion: 0.10
Nodes (17): check_extraction(), check_outgoing(), _money(), _same(), second_read(), SecondReading, _strip_item(), _value() (+9 more)

### Community 11 - "streamlit_app.py"
Cohesion: 0.08
Nodes (8): save_upload(), email_configured(), EmailChannel, get_channel(), Incoming, MemoryChannel, strip_quoted(), test_strip_quoted()

### Community 12 - "new-negotiation-dialog.tsx"
Cohesion: 0.16
Nodes (21): sonner, DiscoverDialog(), ImportDialog(), save(), Preview, Eligible, NewNegotiationDialog(), StartResult (+13 more)

### Community 13 - "server.py"
Cohesion: 0.12
Nodes (19): check_supplier_any(), dashboard(), deal_offer(), drafts(), eligible(), get_settings(), item_dict(), items() (+11 more)

### Community 14 - "load_items"
Cohesion: 0.15
Nodes (17): research(), load_items(), load_rules(), load_suppliers(), main(), run_experiment(), save_run(), summarize() (+9 more)

### Community 15 - "Store"
Cohesion: 0.11
Nodes (3): now(), offer_to_json(), Store

### Community 16 - "test_live.py"
Cohesion: 0.16
Nodes (15): LeakyNarrator, test_live_correct_reading_continues(), test_live_leaky_wording_is_replaced(), test_live_reading_not_in_email_goes_to_human(), make_engine(), offer_reply(), reply_to_last(), test_competing_offer_is_cited_and_first_citation_needs_approval() (+7 more)

### Community 17 - "SupplierAgent"
Cohesion: 0.14
Nodes (6): HiddenParams, _rng(), SupplierAgent, test_competition_cites_only_real_offers_and_never_sells_below_minimum(), test_supplier_never_sells_below_minimum(), test_supplier_picks_the_package_that_leaves_it_the_most()

### Community 18 - "experiment.py"
Cohesion: 0.12
Nodes (4): BudgetExceeded, build_targets(), days_until(), export()

### Community 19 - "test_packages_model.py"
Cohesion: 0.15
Nodes (12): assess(), AutonomyCost, needs_approval(), PackageBuyer, needs_escalation(), Session, item(), supplier_for() (+4 more)

### Community 20 - "negotiate_many"
Cohesion: 0.17
Nodes (12): CompetitiveBuyer, run_block(), run_item(), ProfileBook, fill_from_simulation(), negotiate_many(), eligible_suppliers(), fill() (+4 more)

### Community 21 - "Item"
Cohesion: 0.13
Nodes (4): ModelBuyer, Item, best_competing(), clamp_to_limits()

### Community 22 - "components.json"
Cohesion: 0.09
Nodes (21): aliases, components, hooks, lib, ui, utils, iconLibrary, menuAccent (+13 more)

### Community 23 - "test_negotia.py"
Cohesion: 0.18
Nodes (12): AcceptFirstBuyer, Buyer, LLMBuyer, LLMBuyerMove, negotiate(), test_accept_first_takes_valid_quote(), test_competition_improves_on_plain_hybrid(), test_guard_blocks_llm_overshoot() (+4 more)

### Community 24 - "compilerOptions"
Cohesion: 0.11
Nodes (18): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+10 more)

### Community 25 - "conversations.tsx"
Cohesion: 0.18
Nodes (13): Detail, ENDED_BY, Filter(), Thread, ThreadView(), Turn, Tone(), SelectContent() (+5 more)

### Community 26 - "post"
Cohesion: 0.17
Nodes (15): approve(), ApproveBody, check_inbox(), close(), continue_with(), discover(), DiscoverBody, OfferBody (+7 more)

### Community 27 - "item_admin.py"
Cohesion: 0.23
Nodes (9): delete_item(), import_items(), _iso_date(), load_frame(), merge(), normalize(), read_upload(), save() (+1 more)

### Community 28 - "supplier_admin.py"
Cohesion: 0.24
Nodes (9): import_suppliers(), empty_frame(), load_frame(), merge(), _next_id(), normalize(), read_upload(), save() (+1 more)

### Community 29 - "dependencies"
Cohesion: 0.12
Nodes (17): cn, react-dom, recharts, shadcn, tw-animate-css, dependencies, @base-ui/react@^1.9.0, class-variance-authority@^0.7.1 (+9 more)

### Community 30 - "package.json"
Cohesion: 0.16
Nodes (16): tailwindcss, @tailwindcss/turbopack, @types/node, @types/react, @types/react-dom, typescript, devDependencies, tailwindcss@^4 (+8 more)

### Community 31 - "Negotia: סוכן משא ומתן אוטונומי לפריטי מדף"
Cohesion: 0.12
Nodes (15): Negotia: סוכן משא ומתן אוטונומי לפריטי מדף, אבטחה, איך זה בנוי, הגדרה חד-פעמית, הנחות שצריך לאשר מול מרום, הסוכן ההיברידי, הרצה, חיבור הנתונים של התעשייה האווירית (+7 more)

### Community 33 - "NegotiationResult"
Cohesion: 0.22
Nodes (7): rank_deals(), RankedDeal, NegotiationResult, Supplier, check_supplier(), test_rules_filter_banned_country(), test_topsis_prefers_dominant_deal()

### Community 34 - "layout.tsx"
Cohesion: 0.17
Nodes (8): next-themes, next-themes@^0.4.6, geistMono, heebo, metadata, RootLayout(), Toaster(), TooltipProvider()

### Community 35 - "test_supplier_admin.py"
Cohesion: 0.25
Nodes (10): CandidateList, find_suppliers(), SupplierCandidate, frame(), test_find_suppliers_marks_status_without_api(), fake_extract(), test_merge_updates_by_email_and_adds_new(), test_normalize_assigns_ids_and_defaults() (+2 more)

### Community 37 - "pandas"
Cohesion: 0.38
Nodes (7): _num(), package_terms(), frame(), future(), test_dates_are_normalized_and_drive_need_by_days(), test_merge_updates_only_filled_columns(), test_validate_flags_missing_and_bad_values()

### Community 38 - "live.py"
Cohesion: 0.27
Nodes (3): extract_reply(), SupplierReply, test_real_extraction()

### Community 39 - "TemplateNarrator"
Cohesion: 0.31
Nodes (3): TemplateNarrator, test_clean_message_passes(), test_learning_improves_and_respects_limits()

### Community 40 - "_build_memory"
Cohesion: 0.28
Nodes (7): _build_memory(), _fact_json(), memory_build(), memory_get(), _memory_payload(), memory_search(), MemoryBody

### Community 41 - "test_autonomy.py"
Cohesion: 0.52
Nodes (5): item(), test_assess_counts_approvals_delay_and_unreviewed_deals(), test_levels_decide_which_messages_wait(), turn(), test_start_rejects_banned_or_missing_sender()

### Community 43 - "eslint"
Cohesion: 0.33
Nodes (5): eslint, eslint-config-next, eslintConfig, eslint@^9, eslint-config-next@16.4.5

### Community 44 - "progress.tsx"
Cohesion: 0.47
Nodes (3): Progress(), ProgressIndicator(), ProgressTrack()

### Community 45 - "save_items"
Cohesion: 0.50
Nodes (4): put_settings(), RowsBody, save_items(), save_suppliers()

### Community 48 - "scripts"
Cohesion: 0.40
Nodes (5): scripts, build, dev, lint, start

### Community 49 - "AppShell"
Cohesion: 0.50
Nodes (4): AppShell(), badge(), link(), togglePause()

### Community 50 - "web/README.md"
Cohesion: 0.50
Nodes (3): Deploy on Vercel, Getting Started, Learn More

## Knowledge Gaps
- **12 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Offer` connect `Offer` to `test_council.py`, `TelegramBot`, `models.py`, `LiveEngine`, `llm.py`, `streamlit_app.py`, `server.py`, `Store`, `test_live.py`, `SupplierAgent`, `experiment.py`, `test_packages_model.py`, `Item`, `test_negotia.py`, `post`, `NegotiationResult`, `LearningBuyer`, `live.py`, `TemplateNarrator`, `test_autonomy.py`?**
  _High betweenness centrality (0.078) - this node is a cross-community bridge._
- **Are the 22 inferred relationships involving `Offer` (e.g. with `deal_offer()` and `AcceptFirstBuyer`) actually correct?**
  _`Offer` has 22 INFERRED edges - model-reasoned connections that need verification._
- **Should `graph_memory.py` be split into smaller, more focused modules?**
  _Cohesion score 0.05128205128205128 - nodes in this community are weakly interconnected._
- **Why does `Item` connect `Item` to `NegotiationResult`, `test_council.py`, `test_supplier_admin.py`, `LearningBuyer`, `live.py`, `models.py`, `TemplateNarrator`, `Offer`, `llm.py`, `load_items`, `ItemOutcome`, `SupplierAgent`, `experiment.py`, `test_packages_model.py`, `explain`, `negotiate_many`, `test_negotia.py`?**
  _High betweenness centrality (0.052) - this node is a cross-community bridge._
- **Are the 36 inferred relationships involving `Item` (e.g. with `assess()` and `needs_approval()`) actually correct?**
  _`Item` has 36 INFERRED edges - model-reasoned connections that need verification._
- **Should `suppliers/page.tsx` be split into smaller, more focused modules?**
  _Cohesion score 0.09984639016897082 - nodes in this community are weakly interconnected._
- **Why does `Store` connect `Store` to `live.py`, `LiveEngine`, `Offer`, `streamlit_app.py`, `server.py`, `load_items`, `test_live.py`, `experiment.py`?**
  _High betweenness centrality (0.026) - this node is a cross-community bridge._