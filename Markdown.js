// Qt's MarkdownText renders model output. Outside code this changes three things:
// - `<` becomes an entity, because Qt renders raw HTML;
// - an image becomes a plain link, because Qt loads images;
// - a hard line break ("  " or "\" before a newline) becomes a soft one followed by U+2028, the
//   line separator Qt itself uses for <br>. Qt 6.12 inserts a hard break as "\n" (MD_TEXT_BR in
//   qtextmarkdownimporter.cpp), which starts a new block: inside a list, a new numbered item.
//   A break before a block marker is left alone: Markdown ends the paragraph there anyway.
// ponytail: indented (4-space) code blocks are not detected; a `<` there shows as "&lt;".
function sanitize(input) {
  return String(input || "").split(/(```[\s\S]*?```|`[^`\n]*`)/).map(function(part, i) {
    return i % 2 ? part : part.replace(/</g, "&lt;").replace(/!\[/g, "[").replace(/(?: {2,}|\\)\n([ \t]*)(?![\s>#|]|[-*+]\s|\d+[.)]\s|[-=_*`~]{3})/g, "\n$1\u2028")
  }).join("")
}
if (typeof module !== "undefined") module.exports = {sanitize: sanitize};
