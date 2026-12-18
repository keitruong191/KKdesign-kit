/** Synthetic Tailwind config. */
module.exports = {
  content: ['./src/**/*.tsx'],
  theme: {
    extend: {
      colors: { danger: { DEFAULT: '#D92D20' }, promo: '#FF00AA' },
      spacing: { 4: '1rem' },
    },
  },
};
