import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Field, FormDialog, VocabularySelect } from "@/components/form";
import { httpErrorMessage } from "@/lib/http";
import { Input } from "@/ui/input";
import { Textarea } from "@/ui/textarea";
import { DETAIL_KINDS, QUANTITIES, useDecide, type ConceptObject, type Decision, type DetailKind, type Quantity } from "./api";

const NAME = 120;
const TEXT = 800;

export type Opened = { form: "object" } | { form: "link" } | { form: "detail"; one: ConceptObject } | { form: "edit"; one: ConceptObject };

/** Aggiungere o correggere a mano: il modello si completa anche senza fonti. */
export function ModelDialog({ projectId, opened, names, onClose }: { projectId: string; opened: Opened; names: string[]; onClose: () => void }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const save = useDecide(projectId);
  const [name, setName] = useState(opened.form === "edit" ? opened.one.name : "");
  const [other, setOther] = useState("");
  const [quantity, setQuantity] = useState<Quantity | "">("");
  const [kind, setKind] = useState<DetailKind>("activity");
  const [detail, setDetail] = useState("");
  const [first, second, more] = [name.trim(), other.trim(), detail.trim()];
  const sentence = kind === "rule" || kind === "exception";

  const decision = (): Decision | null => {
    switch (opened.form) {
      case "object":
        return first ? { adds: true, fact: { kind: "object", object: first } } : null;
      case "link":
        return first && second && first.toLocaleLowerCase() !== second.toLocaleLowerCase()
          ? { adds: true, fact: { kind: "link", object: first, name: second, quantity: quantity || undefined } } : null;
      case "edit":
        return first && first !== opened.one.name ? { replaces: opened.one.name_decision_id, fact: { kind: "same", object: opened.one.name, name: first } } : null;
      case "detail":
        if (sentence) return more ? { adds: true, fact: { kind, object: opened.one.name, detail: more } } : null;
        return first ? { adds: true, fact: { kind, object: opened.one.name, name: first, detail: (kind !== "activity" && more) || undefined } } : null;
    }
  };
  const ready = decision();
  const title = opened.form === "edit" ? t("objectModel.edit.title") : t(`objectModel.add.${opened.form}`);
  const text = (label: string, value: string, set: (value: string) => void, options: { hint?: string; list?: boolean; required?: boolean } = {}) => (
    <Field label={label} hint={options.hint} required={options.required}>
      {(props) => <Input {...props} value={value} maxLength={NAME} list={options.list ? "object-model-names" : undefined} onChange={(event) => set(event.target.value)} />}
    </Field>
  );
  return (
    <FormDialog open onOpenChange={(open) => !open && onClose()} title={title} description={"one" in opened ? opened.one.name : undefined}
      submitLabel={opened.form === "edit" ? t("objectModel.edit.save") : t("objectModel.add.submit")} isSubmitting={save.isPending} submitDisabled={ready === null}
      error={save.isError ? httpErrorMessage(save.error, t("objectModel.saveFailed")) : null}
      onSubmit={() => { if (ready) save.mutate(ready, { onSuccess: onClose }); }}>
      <datalist id="object-model-names">{names.map((one) => <option key={one} value={one} />)}</datalist>
      {opened.form === "object" && text(t("objectModel.add.name"), name, setName, { required: true })}
      {opened.form === "edit" && text(t("objectModel.edit.name"), name, setName, { hint: t("objectModel.edit.nameHint"), list: true, required: true })}
      {opened.form === "link" && (
        <>
          {text(t("objectModel.add.from"), name, setName, { list: true, required: true })}
          {text(t("objectModel.add.to"), other, setOther, { list: true, required: true })}
          <Field label={t("objectModel.add.quantity")}>
            {(props) => (
              <VocabularySelect {...props} value={quantity} placeholder={t("objectModel.links.undeclared")} onChange={(value) => setQuantity(value as Quantity)}
                options={QUANTITIES.map((value) => ({ value, label: t(`objectModel.quantity.${value}`) }))} />
            )}
          </Field>
        </>
      )}
      {opened.form === "detail" && (
        <>
          <Field label={t("objectModel.add.kind")}>
            {(props) => <VocabularySelect {...props} value={kind} onChange={(value) => setKind(value as DetailKind)} options={DETAIL_KINDS.map((value) => ({ value, label: t(`objectModel.kind.${value}`) }))} />}
          </Field>
          {sentence ? (
            <Field label={t("objectModel.add.text")} required>
              {(props) => <Textarea {...props} rows={3} maxLength={TEXT} value={detail} onChange={(event) => setDetail(event.target.value)} />}
            </Field>
          ) : (
            <>
              {text(t("objectModel.add.name"), name, setName, { required: true })}
              {kind !== "activity" && text(t(kind === "role" ? "objectModel.add.responsibility" : "objectModel.add.previous"), detail, setDetail)}
            </>
          )}
        </>
      )}
    </FormDialog>
  );
}
