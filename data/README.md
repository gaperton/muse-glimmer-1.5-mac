# Test data

RusConTextBench is not bundled here. The anaphora harness expects `coref_anaph.jsonl` from the
`coref_anaph` subset (500 items).

Download from Hugging Face:

```sh
hf download askatasuna/RusConTextBench --repo-type dataset --local-dir data/RusConTextBench
```

Then pass the file path:

```sh
RUSCONTEXT_DATA="$PWD/data/RusConTextBench/coref_anaph.jsonl" python3 bench/harness_anaph_splash.py 50
```

or use `--data /path/to/coref_anaph.jsonl`. If Hugging Face's directory layout is flat, the file
may land at `data/RusConTextBench/coref_anaph.jsonl` or one level down; locate it with
`find data -name coref_anaph.jsonl`.

Dataset: <https://huggingface.co/datasets/askatasuna/RusConTextBench>
