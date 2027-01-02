import { readFileSync } from 'node:fs';
import path from 'node:path';
import { defineConfig } from '@rspress/core';

const { versions, guides } = JSON.parse(
  readFileSync(path.join(import.meta.dirname, 'generated/site.json'), 'utf8')
);

// Where the site is.
const siteOrigin = process.env.SITE_ORIGIN ?? 'https://nodejs-mobile-reborn.github.io';
const base = process.env.SITE_BASE ?? '/';

const description =
  'Run Node.js inside an Android, iOS or React Native app, with npm packages, fetch, SQLite and worker threads.';

export default defineConfig({
  root: 'docs',
  siteOrigin,
  base,
  title: 'nodejs-mobile-reborn',
  description,
  icon: '/favicon.svg',
  logo: '/logo.svg',
  logoText: 'nodejs-mobile-reborn',
  // %VERSION% and the others in the pages.
  replaceRules: [
    { search: /%VERSION%/g, replace: versions.version },
    { search: /%NODE%/g, replace: versions.node },
    { search: /%RN_VERSION%/g, replace: versions.reactNative },
    { search: /%RN_NODE%/g, replace: versions.reactNativeNode },
    { search: /%RN_LIBRARY%/g, replace: versions.reactNativeLibrary },
  ],
  head: [
    // For browsers that can't show favicon.svg, and for the home screen of iPhones.
    ['link', { rel: 'icon', href: `${base}favicon.ico`, sizes: '32x32' }],
    ['link', { rel: 'apple-touch-icon', href: `${base}apple-touch-icon.png` }],
    ['meta', { property: 'og:image', content: `${siteOrigin}${base}og-image.jpg` }],
    ['meta', { name: 'twitter:card', content: 'summary_large_image' }],
  ],
  outDir: 'build',
  lang: 'en',
  llms: true,
  sitemap: true,
  route: { cleanUrls: true },
  globalStyles: path.join(import.meta.dirname, 'theme/styles/index.css'),
  markdown: { link: { checkDeadLinks: true } },
  themeConfig: {
    enableScrollToTop: true,
    footer: {
      message:
        'MIT license. Node.js is a trademark of the OpenJS Foundation, which this project is not part of.',
    },
    editLink: {
      docRepoBaseUrl: 'https://github.com/unofficialmohit/nodejs-mobile-reborn/tree/main/website/docs',
    },
    socialLinks: [
      {
        icon: 'github',
        mode: 'link',
        content: 'https://github.com/unofficialmohit/nodejs-mobile-reborn',
      },
    ],
    nav: [
      { text: 'Docs', link: '/docs/', activeMatch: '^/docs/(?!api/|changelog)' },
      { text: 'API', link: '/docs/api/javascript', activeMatch: '^/docs/api/' },
      { text: 'React Native', link: '/react-native/', activeMatch: '^/react-native/(?!changelog)' },
      {
        text: 'Changelog',
        activeMatch: '^/(docs|react-native)/changelog',
        items: [
          { text: 'Library for Android and iOS', link: '/docs/changelog' },
          { text: 'React Native package', link: '/react-native/changelog' },
        ],
      },
    ],
    sidebar: {
      '/docs/': [
        {
          text: 'Getting started',
          items: [
            { text: 'Introduction', link: '/docs/' },
            { text: 'Quick start', link: '/docs/quick-start' },
            { text: 'Your Node.js project', link: '/docs/project' },
            { text: 'Android', link: '/docs/android' },
            { text: 'iOS', link: '/docs/ios' },
            { text: 'React Native', link: '/react-native/' },
            { text: 'Examples', link: '/docs/examples' },
          ],
        },
        { text: 'Guides', items: guides },
        {
          text: 'API',
          items: [
            { text: 'JavaScript', link: '/docs/api/javascript' },
            { text: 'Android', link: '/docs/api/android' },
            { text: 'iOS', link: '/docs/api/ios' },
            { text: 'Environment variables', link: '/docs/api/environment' },
          ],
        },
        {
          text: 'Good to know',
          items: [
            { text: 'What works differently', link: '/docs/differences' },
            { text: 'Troubleshooting', link: '/docs/troubleshooting' },
            { text: 'Versions and updates', link: '/docs/versions' },
            { text: 'Changelog', link: '/docs/changelog' },
          ],
        },
        {
          text: 'Inside the library',
          items: [
            { text: 'How it is built', link: '/docs/internals/how-it-works' },
            { text: 'Build it yourself', link: '/docs/internals/building' },
            { text: 'Updates and releases', link: '/docs/internals/updates-and-releases' },
          ],
        },
      ],
      '/react-native/': [
        {
          text: 'React Native',
          items: [
            { text: 'Introduction', link: '/react-native/' },
            { text: 'Installation', link: '/react-native/installation' },
            { text: 'Usage', link: '/react-native/usage' },
          ],
        },
        {
          text: 'API',
          items: [
            { text: 'In React Native', link: '/react-native/api-react-native' },
            { text: 'In Node.js', link: '/react-native/api-nodejs' },
          ],
        },
        {
          text: 'Guides',
          items: [
            { text: 'Packages with native code', link: '/react-native/native-packages' },
            { text: 'Configuration', link: '/react-native/configuration' },
            { text: 'Using the library guides', link: '/react-native/library-guides' },
            { text: 'Upgrade from the old package', link: '/react-native/upgrading' },
          ],
        },
        {
          text: 'Good to know',
          items: [
            { text: 'Limitations', link: '/react-native/limitations' },
            { text: 'Troubleshooting', link: '/react-native/troubleshooting' },
            { text: 'Changelog', link: '/react-native/changelog' },
          ],
        },
        {
          text: 'The library below',
          items: [
            { text: 'nodejs-mobile-reborn', link: '/docs/' },
            { text: 'How it is built', link: '/docs/internals/how-it-works' },
          ],
        },
      ],
    },
  },
});
