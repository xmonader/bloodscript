# Website

Plain HTML, CSS and JavaScript, published to GitHub Pages by `.github/workflows/pages.yml` whenever
`site/` changes on `main`. There is no build step except for the playground.

- `playground.wasm` is the real interpreter, built from `playground/`. To update it, set the `rev` in
  `playground/package.blood` to the bloodscript commit you want, then from `playground/`:

      blood pkg lock
      blood build playground.main --target wasm32-wasip1 -o ../playground.wasm

- `samples/` holds the scripts the playground loads.
- To preview, run `python3 -m http.server` in this folder.
- The Recursive font is under the SIL Open Font License, see `fonts/OFL.txt`.
