# React Advanced Odontogram attribution

Source revision [`1bf1c13f808cd2e92148a677599a89d584f12ef5`](https://github.com/ZoliQua/React-Advanced-Odontogram/tree/1bf1c13f808cd2e92148a677599a89d584f12ef5). Original tooth artwork and numbering logic © Zoltán Dul, used under the [MIT License](./LICENSE).

`teeth.svg` retains the neutral outline and highlight geometry from the 26 measured front-view templates under `src/assets/teeth-svgs/measured/`. Talya removed the treatment layers and combined the artwork into an SVG sprite. The Desk script adapts chart order, quadrant mirroring, and primary tooth numbering from `src/anatomy/profiles.ts`, `src/anatomy/measured.ts`, and `src/state/numbering.ts`. Talya displays and stores the distinct primary FDI codes.

The upstream [third-party notices](https://github.com/ZoliQua/React-Advanced-Odontogram/blob/1bf1c13f808cd2e92148a677599a89d584f12ef5/THIRD-PARTY-NOTICES.md) identify the tooth artwork as original MIT-licensed work. This integration uses the artwork and numbering logic. The upstream fonts, libraries and runtime dependencies are outside this integration.
