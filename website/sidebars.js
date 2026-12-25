module.exports = {
  guides: [
    {
      type: 'category',
      label: 'Beginner path',
      collapsed: false,
      link: {
        type: 'generated-index',
        slug: '/',
        description: 'Choose a guide for your role or try the Python bridge with a short example.',
      },
      items: ['beginner', 'start-here', 'first-run', 'troubleshooting', 'feedback-study'],
    },
    {
      type: 'category',
      label: 'Application developers',
      items: ['developers', 'agents', 'installation', 'execution'],
    },
    {
      type: 'category',
      label: 'Python bridge',
      items: ['json', 'adapter', 'program', 'async', 'typing', 'resources', 'errors', 'diagnostics', 'compatibility'],
    },
    {
      type: 'category',
      label: 'Rattle development',
      items: ['project', 'cli', 'toolchain', 'toolchain-requirements', 'build', 'compiler', 'compiler_diagnostics',
        'external-project', 'testing', 'incremental'],
    },
    {
      type: 'category',
      label: 'Verification',
      items: ['contracts', 'verify', 'assumptions', 'action-record'],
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
      items: ['maintainer', 'support', 'security-review', 'redistribution', 'artifacts', 'proof',
        'release-checklist-0.1.3', 'release-checklist-0.1.2', 'release-readiness', 'recovery', 'bot-pr'],
    },
  ],
};
