/* Tailwind colours for the three admin pages. The admin panel is a separate
   server that only ships this folder, so it cannot load the app's copy.
   tests/phase1 checks that the shared names match frontend/public/tailwind-theme.js. */
tailwind.config = {
  theme: {
    extend: {
      colors: {
        'bg-primary': '#0E1014',
        'bg-secondary': '#13161C',
        'bg-card': '#171A21',
        'bg-hover': '#1F232C',
        'border-color': '#2B303B',
        'accent-red': '#F47C70',
        'accent-red-hover': '#FF9A8F',
        'text-primary': '#ECEDF1',
        'text-secondary': '#A3A9B8',
        'text-muted': '#8A91A1',
        'success': '#4FBF8B',
        'warning': '#E8A84C',
        'danger': '#F47C70',
      },
      fontFamily: {
        'inter': ['Inter', 'system-ui', 'sans-serif'],
        'mono': ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
    },
  },
};
