import { useFrontmatter } from '@rspress/core/runtime';
import { Link } from '@rspress/core/theme-original';
import Box from 'pixelarticons/svg/package.svg';
import Download from 'pixelarticons/svg/download.svg';
import Message from 'pixelarticons/svg/message-text.svg';
import Reload from 'pixelarticons/svg/reload.svg';
import Shield from 'pixelarticons/svg/shield.svg';
import Smartphone from 'pixelarticons/svg/smartphone.svg';

/** The names that `icon` can have in docs/index.md. All icons: https://pixelarticons.com */
const ICONS: Record<string, string> = {
  box: Box,
  download: Download,
  message: Message,
  reload: Reload,
  shield: Shield,
  smartphone: Smartphone,
};

export function HomeFeature() {
  const { features } = useFrontmatter().frontmatter;
  return (
    <section className="dw-features">
      {features?.map(({ icon, title, details, link }) => (
        <Link key={title} href={link} className="dw-card">
          <span
            className="dw-card__icon"
            style={{ maskImage: `url("${ICONS[icon]}")` }}
            aria-hidden="true"
          />
          <h2>{title}</h2>
          <p>{details}</p>
        </Link>
      ))}
    </section>
  );
}
