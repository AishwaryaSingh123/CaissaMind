/* The one place that maps Tailwind class names to the design tokens, for pages
   that have not moved to the shared components yet. The values repeat
   src/styles/tokens.css as plain hex, because classes with opacity such as
   bg-accent-gold/20 do not work with CSS variables here. */
tailwind.config = {
  theme: {
    extend: {
      colors: {
        'bg-primary': '#0E1014',
        'bg-secondary': '#13161C',
        'bg-card': '#171A21',
        'bg-hover': '#1F232C',
        'border-color': '#2B303B',
        'accent-gold': '#D4AF5A',
        'accent-gold-hover': '#E6C678',
        'text-primary': '#ECEDF1',
        'text-secondary': '#A3A9B8',
        'text-muted': '#8A91A1',
        'success': '#4FBF8B',
        'warning': '#E8A84C',
        'danger': '#F47C70',
        'engine-blue': '#5AA2F0',
      },
      fontFamily: {
        'inter': ['Inter', 'system-ui', 'sans-serif'],
        'mono': ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
    },
  },
};
