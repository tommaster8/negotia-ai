// Fails when Hebrew interface text has no English version, or is not passed through tr() / localized().
import fs from "node:fs";
import path from "node:path";
import ts from "typescript";

const HEBREW = /[\u0590-\u05FF]/;
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : /\.tsx?$/.test(e.name) ? [path.join(d, e.name)] : []));
const parse = (f) => ts.createSourceFile(f, fs.readFileSync(f, "utf8"), ts.ScriptTarget.Latest, true, f.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
const SKIP = /lib\/(en|i18n)\.ts$|app\/layout\.tsx$|components\/language\.tsx$/;

const known = new Set();
(function collect(n) {
  if (ts.isPropertyAssignment(n) && ts.isStringLiteral(n.name)) known.add(n.name.text);
  ts.forEachChild(n, collect);
})(parse("src/lib/en.ts"));

const problems = [];
let checked = 0;
for (const f of walk("src")) {
  if (SKIP.test(f)) continue;
  const sf = parse(f);
  const report = (n, what, text) => problems.push(`${f}:${sf.getLineAndCharacterOfPosition(n.getStart()).line + 1} ${what}: ${text.trim()}`);
  (function visit(n, wrapped, inFunction) {
    inFunction ||= ts.isFunctionLike(n);
    if (ts.isCallExpression(n) && ["tr", "localized"].includes(n.expression.getText())) wrapped = true;
    if (ts.isJsxText(n) && HEBREW.test(n.text)) report(n, "not translated", n.text);
    if (ts.isTemplateExpression(n) && [n.head, ...n.templateSpans.map((s) => s.literal)].some((p) => HEBREW.test(p.text))) report(n, "use tr() with variables", n.getText());
    if ((ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) && HEBREW.test(n.text)) {
      checked++;
      if (!known.has(n.text)) report(n, "no English text", n.text);
      const compared = ts.isBinaryExpression(n.parent) && /[=!]==/.test(n.parent.operatorToken.getText());
      // Module-level text is read once at load, so only a localized() table (or tr() at the point of use) follows the language
      if (inFunction && !wrapped && !compared) report(n, "not passed through tr()", n.text);
    }
    ts.forEachChild(n, (c) => visit(c, wrapped, inFunction));
  })(sf, false, false);
}
if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`${checked} Hebrew strings, all have English text`);
