# Dialog Input Format (Text)

The `scripts/dialog_tts.py` script supports two common formats, and they can be mixed:

1) `Speaker: text` (both `:` and `：` are accepted)

```
Alice: How was your day?
Bob：Pretty good. How about yours?
```

2) `[Speaker] text`

```
[Narrator] The night is getting deeper.
[Alice] Let's go.
```

Continuation lines for the same utterance are supported. Indent the next line with spaces or tabs:

```
Alice: This is a long sentence
  that continues on the next line.
```

Comments and blank lines:
- Blank lines are ignored.
- Lines starting with `#` or `//` are ignored.
