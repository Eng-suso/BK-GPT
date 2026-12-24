import { useEffect, useRef, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import type { ProjectProcess } from "@/contracts/workspace";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import { useBpmnModelQuery } from "../api";
import { useDrawProcessMutation } from "./api";
import "./split.css";

/** Un processo nato da una suddivisione ha il piano, e il disegno nasce la prima volta che si apre. */
export function ProcessDrawing({ process, children }: { process: ProjectProcess; children: ReactNode }) {
  const { t } = useTranslation("process");
  const model = useBpmnModelQuery(process.bpmnModelId);
  const { mutate, isError } = useDrawProcessMutation(process.id, process.bpmnModelId);
  const asked = useRef(false);
  const missing = model.isSuccess && !model.data.xml;
  useEffect(() => {
    if (!missing || asked.current) return;
    asked.current = true;
    mutate();
  }, [missing, mutate]);

  if (model.isPending) return <Skeleton className="m-6 h-[60vh]" />;
  // Un modello che non si legge lo dice già il canvas, con il suo Riprova.
  if (!missing) return children;
  return <div className="split-drawing">
    {isError
      ? <InlineNotice tone="error" title={t("split.drawing.failed")} action={<Button size="sm" variant="outline" onClick={() => mutate()}>{t("split.drawing.retry")}</Button>}>{t("split.drawing.failedHelp")}</InlineNotice>
      : <div role="status"><Loader2 aria-hidden className="size-5 animate-spin motion-reduce:animate-none" /><p className="font-semibold">{t("split.drawing.busy")}</p><p className="text-sm text-muted-foreground">{t("split.drawing.busyHelp")}</p></div>}
  </div>;
}
