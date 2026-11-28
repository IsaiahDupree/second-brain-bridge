# claude-obsidian retrieval scoring component

Source: <https://github.com/AgriciDaniel/claude-obsidian>, commit
`2e545563172f97f02ecaaaab376ceea1246a0583`, MIT license; see `LICENSE`.
`retrieval_metrics.py` contains the verbatim `score_ranked_pages` function from
`claude_obsidian/retrieval_eval.py` at that revision, with its required typing
imports and a provenance docstring added. It computes per-query recall at 1,
5 and 10, reciprocal rank, and a separate empty-gold result. The function is
pure and does not access the filesystem, network, models or subprocesses.
The source file's Git blob is `4c09e42be26f47ec5b4aa2d308a0d1673a520c3f` and
its SHA-256 is `dd31f586226987bc3a8550cb2ab278b2f3b84a2fea482c0aa296deb9fb81653c`.

This is one inspected scoring function, not the upstream plugin or its full
retrieval evaluator. No hooks, daemons, models, installation scripts, scheduled
tasks or remote provider calls from the upstream repository are installed.
The repository was named in the owner's captured Ryven saved-X article.
