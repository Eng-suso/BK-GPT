import React from "react";
import { useTranslation } from "react-i18next";

import { Choice } from "./ConcludedCases";

/** Una lista che cresce una scelta alla volta: svuotare un campo toglie quella scelta. */
export function Several({ names, options, max, label, more, onChange }: {
  names: string[];
  options: string[];
  max: number;
  label: string;
  more: string;
  onChange: (names: string[]) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <div className="sim-comparison-columns">
      {[...names, ""].slice(0, max).map((name, index) => {
        const left = options.filter((option) => option === name || !names.includes(option));
        if (index > 0 && left.length === 0) return null;
        return (
          <Choice key={index} label={index === 0 ? label : more} value={name} options={left} empty={t("simulation.eventLog.times.none")}
            onChange={(next) => onChange([...names.slice(0, index), ...(next ? [next] : []), ...names.slice(index + 1)])} />
        );
      })}
    </div>
  );
}
