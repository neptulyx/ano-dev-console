# Work on the Anodizing Dev console

- Search `docs/MANUAL.md` for the page that you change and correct the steps. The operator works from it.
- Page decisions of the owner: the fewest clicks, a list in place of typing, and no check box or dialog that only confirms.
  Put saved items in a list at the top and paths in **More settings**. Set `motion` on each button that moves a device.
- Before the last commit, set `ANODIZING_PYTHON` and run `src/anodizing-modules/tools/test-all.bash`.
  It runs all tests of both repositories in about two minutes.
- Keep the priority IPC Stop path, the browser enrollment checks and the IPC authority checks. Test with fake clients.
- Keep site data and private keys outside Git.
