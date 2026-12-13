# Internationalization quality

The V10 interface has matching en-US and zh-CN dictionaries of 565 entries. Browser tests verified selection from en-GB and zh-TW, manual switching, persistence after reload, and a failed-English-catalog fallback to Chinese. An output language selector localizes chart-generated annotations and export summary headings. The English output default preserves existing API use. Data, user-supplied labels, identifiers, model content and calculation settings retain their original representation.

The check verifies dictionary parity, nonempty values, markup skeleton, placeholders and the shell keys. It establishes 100% parity for enrolled keys. A separate inventory found 993 distinct contiguous Han fragments in the V10 script. These fragments include identifiers, lookup keys, and fallback text and are unsuitable as a coverage denominator. The V9 settings UI, legacy CLI, provider messages, job diagnostics, some V10 composite labels and full history documentation still require translation or migration to message codes.

[Developer instructions](development.md)
