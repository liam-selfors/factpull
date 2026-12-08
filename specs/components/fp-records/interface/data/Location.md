# `Location`

```json
{"row": null, "column": null, "pointer": null, "start": 120, "end": 129, "page": 2}
```

Exactly one of these groups is set and the other fields are `null`:
`row` and `column` (a table cell; `row` is 1-based, excluding the header),
`pointer` (a JSON pointer into a tree), or `start` and `end` (a 0-based,
end-exclusive character range into extracted text, with `page` optional).
