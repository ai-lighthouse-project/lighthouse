// An image a call's result holds (an agent's screenshot, a picture it read), as stored in its event: agents.image,
// through the page's `lighthouse` (bytes, its media type), shown from a URL of the browser's own (a Blob's) -- not the page's
// /api/image -- made once for each and kept while the page is, the oldest let go of past KEPT_IMAGES.
import { useEffect, useState } from "react";
import { lighthouse } from "../../core/features";

/** How many images' URLs are kept. */
export const KEPT_IMAGES = 64;

const urls = new Map<string, Promise<string>>();

/** The URL of the image of call `call` stored in event `row` of group `gatherer`, once it is fetched. */
export function imageUrl(gatherer: string, row: number, call: string): Promise<string> {
  const k = `${gatherer}\u0000${row}\u0000${call}`;
  let url = urls.get(k);
  if (!url) {
    url = lighthouse.system.agents.image(row, call, { group: gatherer }).then((got) => {
      const { type, data } = got as { type: string; data: Uint8Array };
      return URL.createObjectURL(new Blob([data as BlobPart], { type }));
    });
    url.catch(() => urls.delete(k)); // (fetched again when next shown)
    urls.set(k, url);
    for (const [old, u] of urls) {
      if (urls.size <= KEPT_IMAGES) break;
      urls.delete(old);
      void u.then(
        (made) => URL.revokeObjectURL(made),
        () => {},
      );
    }
  }
  return url;
}

/** The image, linked to itself (opened alone in a new tab); nothing until it is fetched, or if it cannot be. */
export function CallImage({ gatherer, row, call }: { gatherer: string; row: number; call: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let mine = true;
    imageUrl(gatherer, row, call).then(
      (u) => mine && setSrc(u),
      () => mine && setSrc(null),
    );
    return () => {
      mine = false;
    };
  }, [gatherer, row, call]);
  return (
    <a className="fv-img" target="_blank" rel="noopener" href={src ?? undefined}>
      {src ? <img alt="Image the agent viewed" src={src} /> : null}
    </a>
  );
}
