const assert = require('node:assert/strict');
const { sanitize } = require('../Markdown.js');
const result = sanitize('**meaning** ![image](https://example.invalid/x) <img src="https://example.invalid/x">');
assert.doesNotMatch(result, /!\[|<img/);
assert.match(result, /\[image\]\(https:\/\/example\.invalid\/x\) &lt;img/);
assert.match(result, /\*\*meaning\*\*/);
// Code keeps its text as written.
assert.equal(sanitize('`a<b>` and\n```\n<tag> ![x](y)\n```'), '`a<b>` and\n```\n<tag> ![x](y)\n```');
// Hard breaks become a line separator; Qt would number each broken line inside a list item.
assert.equal(sanitize('1. **Translation:**  \n   text\n2. **Meaning:**\\\n   more'), '1. **Translation:**\n   \u2028text\n2. **Meaning:**\n   \u2028more');
// Before a block marker or a blank line there is no break to keep.
assert.equal(sanitize('a  \n- b\nc  \n\nd  \n---'), 'a  \n- b\nc  \n\nd  \n---');
