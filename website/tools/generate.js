// Makes the pages that are already written elsewhere in this repository, and looks
// up the versions that the site names:
//
//   docs/guides.md                 one page for each "##" section
//   docs/how-it-works.md           one page
//   docs/updates-and-releases.md   one page
//   CHANGELOG.md                   one page
//
// The upgrade guide and a second changelog come from the repository of the React Native
// package, from its newest release on npm.
//
// This way every guide has to be changed in one place only. The results are not in git.
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';

const WEBSITE = join(import.meta.dirname, '..');
const ROOT = join(WEBSITE, '..');
const PAGES = join(WEBSITE, 'docs/docs');
const GITHUB = 'https://github.com/unofficialmohit/nodejs-mobile-reborn';
const REACT_NATIVE = 'nodejs-mobile-react-native-reborn';

const read = (path) => readFileSync(join(ROOT, path), 'utf8');

/** The addresses of the pages made here. The theme shows no link for editing them. */
const generated = [];

function write(path, text) {
  if (path.endsWith('.md')) generated.push(path.slice(join(WEBSITE, 'docs').length, -'.md'.length));
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, text);
}

/** The name that GitHub gives to the anchor of a heading. */
const slug = (heading) =>
  heading
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s_-]/gu, '')
    .trim()
    .replace(/\s/g, '-');

async function getText(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(30_000) });
  if (!response.ok) throw new Error(`${url} answered ${response.status}`);
  return response.text();
}

const getJson = async (url) => JSON.parse(await getText(url));

const reactNativeFile = (version, path) =>
  getText(
    `https://raw.githubusercontent.com/unofficialmohit/${REACT_NATIVE}/v${version}/${path}`
  );

async function findVersions() {
  const { version } = await getJson(
    `https://registry.npmjs.org/${REACT_NATIVE}/latest`
  );
  const release = JSON.parse(await reactNativeFile(version, 'node-release.json'));
  return {
    version: read('VERSION').trim(),
    node: read('engine/node-version.txt').trim().replace(/^v/, ''),
    reactNative: version,
    reactNativeNode: release.node,
    reactNativeLibrary: release.version,
  };
}

const guides = read('docs/guides.md')
  .split(/^## /m)
  .slice(1)
  .map((section) => {
    const [title, ...lines] = section.split('\n');
    return { title, slug: slug(title), text: lines.join('\n').trim() };
  });

/** Where an anchor of docs/guides.md is on the site. */
function findGuide(anchor) {
  for (const guide of guides) {
    if (guide.slug === anchor) return `/docs/guides/${guide.slug}`;
    const headings = [...guide.text.matchAll(/^#{3,} (.+)$/gm)];
    if (headings.some(([, heading]) => slug(heading) === anchor)) {
      return `/docs/guides/${guide.slug}#${anchor}`;
    }
  }
  throw new Error(`docs/guides.md has no section #${anchor}`);
}

/** Turns links between files of the repository into links of the site or to GitHub. */
function convertLinks(text, source) {
  return text.replace(
    /\[([^\]]+)\]\((?!https?:|mailto:)([^)#]*)(?:#([^)]+))?\)/g,
    (match, label, file, anchor) => {
      const path = file
        ? join(dirname(source), file)
        : source;
      const hash = anchor ? `#${anchor}` : '';
      if (path === 'README.md') return '[the quick start](/docs/quick-start)';
      if (path === 'docs/guides.md') {
        return `[${label}](${anchor ? findGuide(anchor) : '/docs/'})`;
      }
      if (path === source) return match;
      if (path === 'docs/how-it-works.md' || path === 'docs/updates-and-releases.md') {
        return `[${label}](/docs/internals/${path.slice(5, -3)}${hash})`;
      }
      return `[${label}](${GITHUB}/blob/main/${path}${hash})`;
    }
  );
}

const versions = await findVersions();

rmSync(join(PAGES, 'guides'), { recursive: true, force: true });
for (const { title, slug: name, text } of guides) {
  const page = convertLinks(text, 'docs/guides.md')
    .replace(/^###/gm, '##')
    .replace(/(:nodejs-mobile-reborn:)\d+\.\d+\.\d+/g, `$1${versions.version}`);
  write(
    join(PAGES, `guides/${name}.md`),
    `# ${title}\n\n${page}\n`
  );
}
for (const name of ['how-it-works', 'updates-and-releases']) {
  const source = `docs/${name}.md`;
  write(
    join(PAGES, `internals/${name}.md`),
    convertLinks(read(source), source)
  );
}

/** Puts a title and a link to the other changelog in place of the title of the file. */
const startChangelog = (text, title, other) =>
  text.replace(/^# .+\n/, `# ${title}\n\n:::tip\n${other}\n:::\n`);

write(
  join(PAGES, 'changelog.md'),
  startChangelog(
    convertLinks(read('CHANGELOG.md'), 'CHANGELOG.md'),
    'Changelog',
    'This is about the library for Android and iOS. The React Native package has [its own changelog](/react-native/changelog).'
  )
);

/** Where sections in the README of the React Native package are on the site. */
const README_SECTIONS = {
  'faster-starts': 'api-nodejs#compile-cache',
  'keeplisteningserver': 'api-nodejs#keep-listening',
  'minimum-version-of-ios': 'installation#minimum-version-of-ios',
  'slow-code-on-ios': 'api-nodejs#slow-code',
};

/** Like convertLinks. What the site does not have stays a link to GitHub. */
function convertReactNativeLinks(text) {
  const github = `https://github.com/unofficialmohit/${REACT_NATIVE}/blob/main`;
  return text
    .replace(/\]\(README\.md#([^)]+)\)/g, (match, anchor) =>
      anchor in README_SECTIONS
        ? `](/react-native/${README_SECTIONS[anchor]})`
        : match
    )
    .replaceAll(`](${GITHUB}/blob/main/docs/guides.md#`, '](guides.md#')
    .replace(/\]\(guides\.md#([^)]+)\)/g, (match, anchor) => {
      try {
        return `](${findGuide(anchor)})`;
      } catch {
        // An old entry may name a section that has another name today.
        return `](${GITHUB}/blob/main/docs/guides.md#${anchor})`;
      }
    })
    .replace(/\]\((?!https?:|\/)([^)]+)\)/g, `](${github}/$1)`);
}

write(
  join(WEBSITE, 'docs/react-native/changelog.md'),
  startChangelog(
    convertReactNativeLinks(
      await reactNativeFile(versions.reactNative, 'CHANGELOG.md')
    ),
    'Changelog of the React Native package',
    'The library with Node.js that this package contains has [its own changelog](/docs/changelog).'
  )
);
const upgrading = await reactNativeFile(versions.reactNative, 'docs/UPGRADING.md');
write(
  join(WEBSITE, 'docs/react-native/upgrading.md'),
  upgrading.replaceAll('(../README.md#', '(/react-native/installation#')
);
write(
  join(WEBSITE, 'generated/site.json'),
  JSON.stringify(
    {
      versions,
      generated,
      guides: guides.map(({ title, slug: name }) => ({
        text: title,
        link: `/docs/guides/${name}`,
      })),
    },
    null,
    2
  )
);
// Tells the workflow if the published site is still up to date.
write(
  join(WEBSITE, 'docs/public/versions.txt'),
  `${versions.version} ${versions.node} ${versions.reactNative}\n`
);
console.log(`${guides.length} guides, versions ${JSON.stringify(versions)}`);
