import * as React from "react";

export type HorizontalOverflow = { scrolls: boolean; before: boolean; after: boolean };

/**
 * Whether an element scrolls horizontally, and whether content is hidden past
 * its start or end edge. `viewportVar`, when given, receives the element's
 * visible width so full-width children can size to what is on screen.
 */
export function useHorizontalOverflow(
  ref: React.RefObject<HTMLElement | null>,
  viewportVar?: string,
): HorizontalOverflow {
  const [state, setState] = React.useState<HorizontalOverflow>({ scrolls: false, before: false, after: false });
  React.useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const measure = () => {
      const overflow = element.scrollWidth - element.clientWidth;
      if (viewportVar) {
        const viewport = `${element.clientWidth}px`;
        if (element.style.getPropertyValue(viewportVar) !== viewport) element.style.setProperty(viewportVar, viewport);
      }
      const next = { scrolls: overflow > 1, before: overflow > 1 && element.scrollLeft > 1, after: overflow > 1 && element.scrollLeft < overflow - 1 };
      setState(previous => previous.scrolls === next.scrolls && previous.before === next.before && previous.after === next.after ? previous : next);
    };
    measure();
    element.addEventListener("scroll", measure, { passive: true });
    if (typeof ResizeObserver === "undefined") return () => element.removeEventListener("scroll", measure);
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    const content = element.firstElementChild;
    if (content) observer.observe(content);
    return () => { observer.disconnect(); element.removeEventListener("scroll", measure); };
  }, [ref, viewportVar]);
  return state;
}
