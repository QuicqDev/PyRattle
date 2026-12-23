const {visit} = require('unist-util-visit');
const {guides} = require('./sidebars');

const repository = 'https://github.com/QuicqDev/PyRattle';

// Guides live directly in docs/. Links above it refer to repository files.
function repositoryLinks() {
  return (tree) => {
    visit(tree, ['link', 'definition'], (node) => {
      if (node.url === 'api/README.md') {
        node.url = 'pathname:///api/';
        return;
      }
      if (node.url.startsWith('../')) {
        const view = node.url.endsWith('/') ? 'tree' : 'blob';
        node.url = `${repository}/${view}/main/${node.url.slice(3)}`;
      }
    });
  };
}

module.exports = {
  title: 'PyRattle',
  url: 'https://quicqdev.github.io',
  baseUrl: '/PyRattle/',
  trailingSlash: true,
  staticDirectories: ['static', '../docs/assets'],
  favicon: 'pyrattle.svg',
  onBrokenLinks: 'throw',
  onBrokenAnchors: 'throw',
  markdown: {
    format: 'md',
    hooks: {onBrokenMarkdownLinks: 'throw'},
  },
  presets: [
    ['classic', {
      // The patched domutils override is incompatible with the blog feed's Cheerio selectors.
      blog: false,
      docs: {
        path: '../docs',
        include: guides.flatMap(({items}) => items.map((id) => `${id}.md`)),
        sidebarPath: './sidebars.js',
        beforeDefaultRemarkPlugins: [repositoryLinks],
      },
      theme: {customCss: './src/custom.css'},
    }],
  ],
  headTags: [{
    tagName: 'link',
    attributes: {rel: 'alternate', type: 'text/plain', title: 'Guide index for agents', href: '/PyRattle/llms.txt'},
  }],
  themeConfig: {
    colorMode: {respectPrefersColorScheme: true},
    navbar: {
      title: 'PyRattle',
      logo: {alt: '', src: 'pyrattle.svg'},
      items: [
        {to: '/docs/', label: 'Guides', position: 'left'},
        // Use plain HTML to omit the external-link icon for this same-tab static page.
        {href: 'pathname:///api/', html: 'API', target: '_self', position: 'left'},
        {href: 'pathname:///llms.txt', html: 'llms.txt', target: '_self', position: 'right'},
        {href: repository, label: 'GitHub', position: 'right'},
      ],
    },
    prism: {additionalLanguages: ['bash', 'python']},
  },
};
