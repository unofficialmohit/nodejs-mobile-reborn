import { EditLink as DefaultEditLink, HomeLayout as DefaultHomeLayout } from '@rspress/core/theme-original';
import { usePage } from '@rspress/core/runtime';

import site from '../generated/site.json';
import { Banner } from './home/Banner';
import { Showcase } from './home/Showcase';

export * from '@rspress/core/theme-original';
export { Button } from './Button';
export { HomeFeature } from './home/Feature';
export { HomeFooter } from './home/Footer';
export { HomeHero } from './home/Hero';

/** The pages that tools/generate.js makes are no files of the website, so their link would lead nowhere. */
export function EditLink(props: { isOutline?: boolean }) {
  return site.generated.includes(usePage().page.routePath) ? null : <DefaultEditLink {...props} />;
}

export function HomeLayout() {
  return (
    <DefaultHomeLayout
      afterFeatures={
        <>
          <Showcase />
          <Banner />
        </>
      }
    />
  );
}
