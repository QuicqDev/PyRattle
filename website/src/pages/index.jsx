import React from 'react';
import Layout from '@theme/Layout';
import Link from '@docusaurus/Link';
import useBaseUrl from '@docusaurus/useBaseUrl';

const topics = [
  ['Python bridge', 'Send text or JSON to a process and read its output.', 'execution'],
  ['Rattle development', 'Build a trusted executable from Rattle source.', 'build'],
  ['Troubleshooting', 'Diagnose installation, process and protocol errors.', 'troubleshooting'],
];

export default function Home() {
  return (
    <Layout title="Documentation" description="Call compiled Rattle programs from Python.">
      <main className="container home">
        <header>
          <div>
            <h1>PyRattle</h1>
            <p>Call compiled Rattle programs from Python with UTF-8 text or JSON over standard I/O.</p>
            <Link className="button button--primary button--lg"
              to="/docs/first-run/">
              Get started
            </Link>
          </div>
          <img src={useBaseUrl('/pyrattle.svg')} alt="" width="240" height="240" />
        </header>
        <nav aria-label="Featured guides">
          {topics.map(([title, summary, slug]) => (
            <Link key={slug} to={`/docs/${slug}/`}>
              <h2>{title} <span aria-hidden="true">→</span></h2>
              <p>{summary}</p>
            </Link>
          ))}
        </nav>
      </main>
    </Layout>
  );
}
