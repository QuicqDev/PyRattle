module.exports = {
  guides: [
    {
      type: 'category',
      label: 'Getting started',
      collapsed: false,
      link: {
        type: 'generated-index',
        slug: '/',
        description: 'Choose a guide for your role or try the Python bridge with a short example.',
      },
      items: ['start-here', 'first-run', 'developers', 'agents', 'installation', 'execution', 'troubleshooting'],
    },
    {
      type: 'category',
      label: 'Python bridge',
      items: ['json', 'adapter', 'program', 'async', 'typing', 'resources', 'diagnostics', 'compatibility'],
    },
    {
      type: 'category',
      label: 'Rattle development',
      items: ['project', 'cli', 'toolchain', 'toolchain-requirements', 'build', 'compiler', 'compiler_diagnostics',
        'artifacts', 'external-project', 'testing', 'incremental'],
    },
    {
      type: 'category',
      label: 'Verification',
      items: ['contracts', 'verify', 'proof', 'assumptions'],
    },
    {
      type: 'category',
      label: 'Protocols and integration',
      items: ['protocol', 'fragmentation', 'zlib', 'integration', 'trusted-integration',
        'live-validation', 'project-regressions'],
    },
    {
      type: 'category',
      label: 'Performance',
      items: ['performance', 'import-cost', 'workers'],
    },
    {
      type: 'category',
      label: 'Maintenance and releases',
      items: ['support', 'security-review', 'redistribution', 'release-readiness', 'recovery', 'bot-pr'],
    },
  ],
};
