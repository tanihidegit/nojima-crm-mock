Minimal synthetic excerpts of the upstream documents (PRs #23, #24, #25, #26, #27) that
`check_loader_spec.py` relies on. They contain only the facts the checker verifies, so the
test needs no git refs and no other PR to be merged. Fictional/placeholder content only.
When the real files exist in the working tree, `--source-root .` (the default for the CLI)
checks them instead.
