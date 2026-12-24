import React from 'react';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import Layout from '@theme/Layout';
import Link from '@docusaurus/Link';
import useBaseUrl from '@docusaurus/useBaseUrl';

const paths = [
  {
    slug: 'start-here',
    title: 'New to PyRattle',
    summary: 'Learn what PyRattle does and what you need to try it. This guide is for non-developers.',
    action: 'Start here',
    icon: <><circle cx="12" cy="12" r="9" /><path d="m16 8-2.5 5.5L8 16l2.5-5.5Z" /></>,
  },
  {
    slug: 'developers',
    title: 'Developers',
    summary: 'Choose a package version, call a program from Python and handle its output and errors.',
    action: 'Open the developer guide',
    icon: <path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16" />,
  },
  {
    slug: 'agents',
    title: 'AI agents',
    summary: 'Find the right reference, check which features are available and verify results before reporting them.',
    action: 'Open the agent guide',
    icon: <><rect x="3" y="7" width="18" height="13" rx="4" /><path d="M12 7V3m-2 0h4M8.5 12v2m7-2v2M10 17h4" /></>,
  },
];

const shortcuts = [
  ['Try text and JSON', 'first-run'],
  ['Run a process', 'execution'],
  ['Build a Rattle program', 'build'],
  ['Troubleshoot errors', 'troubleshooting'],
];

function GuideFinder() {
  const {siteConfig: {customFields: {guideIndex}}} = useDocusaurusContext();
  const [query, setQuery] = React.useState('');
  const terms = query.trim().toLowerCase().split(/\s+/);
  const matches = [];
  const headingMatches = [];
  if (query.trim()) {
    for (const guide of guideIndex) {
      const {title, slug, category, headings} = guide;
      const label = `${title} ${slug} ${category}`.toLowerCase();
      const text = `${label} ${headings.join(' ').toLowerCase()}`;
      if (terms.every(term => label.includes(term))) matches.push(guide);
      else if (terms.every(term => text.includes(term))) headingMatches.push(guide);
    }
    matches.push(...headingMatches);
  }

  return (
    <div className="guide-finder" role="search" aria-label="Guides">
      <label htmlFor="guide-query">Find a guide</label>
      <input id="guide-query" type="search" placeholder="Try JSON, asyncio or support"
        value={query} onChange={event => setQuery(event.target.value)}
        onKeyDown={event => { if (event.key === 'Escape') setQuery(''); }} />
      <div role="status">
        {query.trim() && (matches.length
          ? `${matches.length} ${matches.length === 1 ? 'guide' : 'guides'}`
          : 'No matching guides. Try a different title, category or heading.')}
      </div>
      {matches.length > 0 && (
        <ul>
          {matches.map(({title, slug, category}) => (
            <li key={slug}>
              <Link to={`/docs/${slug}/`}>{title}<small>{category}</small></Link>
            </li>
          ))}
        </ul>
      )}
      <a href={useBaseUrl('/api/')}>Search the API by revision <span aria-hidden="true">→</span></a>
    </div>
  );
}

function BridgeDiagram() {
  return (
    <svg className="bridge-diagram" viewBox="0 0 400 170" aria-hidden="true">
      <defs>
        <pattern id="grid" width="14" height="14" patternUnits="userSpaceOnUse">
          <circle cx="4" cy="4" r="1" fill="currentColor" opacity=".18" />
        </pattern>
      </defs>
      <rect width="400" height="170" fill="url(#grid)" />
      <g fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M95 69H292M305 101H108" />
        <rect className="endpoint" x="12" y="57" width="83" height="56" rx="10" />
        <rect className="endpoint" x="305" y="57" width="83" height="56" rx="10" />
        <path d="m284 62 8 7-8 7M116 94l-8 7 8 7" />
      </g>
      <g textAnchor="middle" fill="currentColor" fontSize="16" fontWeight="600">
        <text x="54" y="91">Python</text>
        <text x="346" y="91">Rattle</text>
      </g>
      <circle className="endpoint" cx="200" cy="85" r="68" />
      <image href={useBaseUrl('/pyrattle.svg')} x="142" y="27" width="116" height="116" />
    </svg>
  );
}

export default function Home() {
  return (
    <Layout title="Documentation" description="Learn how PyRattle connects Python to compiled Rattle programs. Find setup instructions, developer guides and references for AI agents.">
      <main className="home">
        <header className="home-intro">
          <div>
            <p className="home-label">Documentation</p>
            <h1>PyRattle</h1>
            <p>Run a compiled Rattle program from Python. Send text or JSON and read the reply.</p>
            <GuideFinder />
          </div>
          <BridgeDiagram />
        </header>

        <nav aria-label="Choose a starting point" className="home-paths">
          {paths.map(({title, summary, slug, action, icon}) => (
            <Link key={slug} to={`/docs/${slug}/`}>
              <svg aria-hidden="true" viewBox="0 0 24 24" width="28" height="28"
                fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                {icon}
              </svg>
              <h2>{title}</h2>
              <p>{summary}</p>
              <span>{action} <span aria-hidden="true">→</span></span>
            </Link>
          ))}
        </nav>

        <div className="home-details">
          <nav aria-labelledby="quick-guides">
            <h2 id="quick-guides">Quick guides</h2>
            {shortcuts.map(([label, slug]) => (
              <Link key={slug} to={`/docs/${slug}/`}>{label} <span aria-hidden="true">→</span></Link>
            ))}
          </nav>
          <section aria-labelledby="versions">
            <h2 id="versions">Versions and support</h2>
            <p>Install <Link to="/docs/installation/"><code>pyrattl==0.1.3</code></Link> from PyPI. For a source build, match the Git commit to the <Link href="pathname:///api/">API reference</Link>.</p>
            <p>The Python bridge supports CPython 3.10–3.15 on Ubuntu 24.04 x86-64. Native Rattle execution and compiler support are still unverified.</p>
            <Link to="/docs/support/">Check the support matrix <span aria-hidden="true">→</span></Link>
          </section>
        </div>
      </main>
    </Layout>
  );
}
