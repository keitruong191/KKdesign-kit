// Synthetic JS/TS theme with deliberate drift from examples/code/ds.
import { base } from './base';

export const theme = {
  colors: {
    brand: { primary: '#2457A6' },
    info: '#0B70CB',               // drift: DS info is #0B6BCB
    dark: { surface: '#111111' },
    ...base.colors,                // spread: not read
  },
  radii: { md: 8 },
  shadows: { card: `0 1px ${2}px` },
};
