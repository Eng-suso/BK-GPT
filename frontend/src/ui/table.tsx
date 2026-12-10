import * as React from "react"

import { cn } from "@/lib/utils"

/**
 * Il contenitore scorre in orizzontale sui viewport stretti. Quando scorre
 * davvero deve prendere il fuoco, altrimenti da tastiera la parte nascosta
 * non si raggiunge (WCAG 2.1.1, axe `scrollable-region-focusable`); quando non
 * scorre resta fuori dal giro del Tab.
 */
function useScrollsHorizontally(ref: React.RefObject<HTMLDivElement | null>): { scrolls: boolean; before: boolean; after: boolean } {
  const [state, setState] = React.useState({ scrolls: false, before: false, after: false })
  React.useLayoutEffect(() => {
    const element = ref.current
    if (!element) return
    const measure = () => {
      const overflow = element.scrollWidth - element.clientWidth
      // Full-width rows (empty states) size to what is visible, not to the columns.
      const viewport = `${element.clientWidth}px`
      if (element.style.getPropertyValue("--table-viewport") !== viewport) element.style.setProperty("--table-viewport", viewport)
      const next = { scrolls: overflow > 1, before: overflow > 1 && element.scrollLeft > 1, after: overflow > 1 && element.scrollLeft < overflow - 1 }
      setState(previous => previous.scrolls === next.scrolls && previous.before === next.before && previous.after === next.after ? previous : next)
    }
    measure()
    element.addEventListener("scroll", measure, { passive: true })
    if (typeof ResizeObserver === "undefined") return () => element.removeEventListener("scroll", measure)
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    const table = element.firstElementChild
    if (table) observer.observe(table)
    return () => { observer.disconnect(); element.removeEventListener("scroll", measure) }
  }, [ref])
  return state
}

function Table({ className, ...props }: React.ComponentProps<"table">) {
  const containerRef = React.useRef<HTMLDivElement>(null)
  const { scrolls, before, after } = useScrollsHorizontally(containerRef)
  // Columns hidden past the edge are announced by a soft shade on that edge,
  // so a narrow window never silently drops "Stato" or "Avanzamento".
  return (
    <div data-slot="table-frame" className="relative min-w-0">
      <div
        ref={containerRef}
        data-slot="table-container"
        className="relative w-full overflow-x-auto focus-visible:outline-2 focus-visible:outline-ring"
        tabIndex={scrolls ? 0 : undefined}
      >
        <table
          data-slot="table"
          className={cn("w-full caption-bottom text-sm", className)}
          {...props}
        />
      </div>
      <span aria-hidden data-slot="table-overflow-start" className={cn("pointer-events-none absolute inset-y-0 left-0 w-6 bg-gradient-to-r from-foreground/10 to-transparent transition-opacity", before ? "opacity-100" : "opacity-0")} />
      <span aria-hidden data-slot="table-overflow-end" className={cn("pointer-events-none absolute inset-y-0 right-0 w-6 bg-gradient-to-l from-foreground/10 to-transparent transition-opacity", after ? "opacity-100" : "opacity-0")} />
    </div>
  )
}

function TableHeader({ className, ...props }: React.ComponentProps<"thead">) {
  return (
    <thead
      data-slot="table-header"
      className={cn("[&_tr]:border-b", className)}
      {...props}
    />
  )
}

function TableBody({ className, ...props }: React.ComponentProps<"tbody">) {
  return (
    <tbody
      data-slot="table-body"
      className={cn("[&_tr:last-child]:border-0", className)}
      {...props}
    />
  )
}

function TableFooter({ className, ...props }: React.ComponentProps<"tfoot">) {
  return (
    <tfoot
      data-slot="table-footer"
      className={cn(
        "border-t bg-muted/50 font-medium [&>tr]:last:border-b-0",
        className
      )}
      {...props}
    />
  )
}

function TableRow({ className, ...props }: React.ComponentProps<"tr">) {
  return (
    <tr
      data-slot="table-row"
      className={cn(
        "border-b transition-colors hover:bg-muted/50 has-aria-expanded:bg-muted/50 data-[state=selected]:bg-muted",
        className
      )}
      {...props}
    />
  )
}

function TableHead({ className, ...props }: React.ComponentProps<"th">) {
  return (
    <th
      data-slot="table-head"
      className={cn(
        "h-10 px-2 text-left align-middle font-medium whitespace-nowrap text-foreground [&:has([role=checkbox])]:pr-0 [&>[role=checkbox]]:translate-y-[2px]",
        className
      )}
      {...props}
    />
  )
}

function TableCell({ className, ...props }: React.ComponentProps<"td">) {
  return (
    <td
      data-slot="table-cell"
      className={cn(
        "p-2 align-middle whitespace-nowrap [&:has([role=checkbox])]:pr-0 [&>[role=checkbox]]:translate-y-[2px]",
        className
      )}
      {...props}
    />
  )
}

function TableCaption({
  className,
  ...props
}: React.ComponentProps<"caption">) {
  return (
    <caption
      data-slot="table-caption"
      className={cn("mt-4 text-sm text-muted-foreground", className)}
      {...props}
    />
  )
}

export {
  Table,
  TableHeader,
  TableBody,
  TableFooter,
  TableHead,
  TableRow,
  TableCell,
  TableCaption,
}
