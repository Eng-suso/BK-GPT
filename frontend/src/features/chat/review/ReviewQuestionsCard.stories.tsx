import type { Meta, StoryObj } from "@storybook/react";

import { ReviewQuestionsCard } from "./ReviewQuestionsCard";
import "../chat.css";

const meta: Meta<typeof ReviewQuestionsCard> = {
  title: "Chat/ReviewQuestionsCard",
  component: ReviewQuestionsCard,
  parameters: { layout: "padded" },
  args: {
    isAnswering: false,
    onAnswer: async () => {},
  },
};
export default meta;
type Story = StoryObj<typeof ReviewQuestionsCard>;

export const WithAlternatives: Story = {
  args: {
    questions: [
      {
        question_id: "chi-approva-oltre-10k",
        question: "Chi approva un ordine sopra i 10.000 euro?",
        severity: "blocking",
        affects: "decision",
        options: [
          {
            label: "Direzione amministrativa",
            implication: "Aggiunge un passaggio di approvazione dopo la verifica del credito",
          },
          {
            label: "Il responsabile commerciale",
            implication: "L'approvazione resta dentro Sales, senza un nuovo ruolo",
          },
          {
            label: "Nessuno: è automatico",
            implication: "Il punto di decisione sparisce dal disegno",
          },
        ],
        answer: null,
      },
    ],
  },
};

export const SeveralQuestions: Story = {
  args: {
    questions: [
      {
        question_id: "cosa-succede-se-il-credito-non-passa",
        question: "Cosa succede se la verifica del credito non passa?",
        severity: "non_blocking",
        options: [
          { label: "L'ordine viene rifiutato", implication: "Percorso alternativo che chiude il processo" },
          { label: "Si chiede un pagamento anticipato", implication: "Percorso alternativo che rientra nel flusso" },
        ],
        answer: null,
      },
      {
        question_id: "chi-approva-oltre-10k",
        question: "Chi approva un ordine sopra i 10.000 euro?",
        severity: "blocking",
        options: [
          { label: "Direzione amministrativa", implication: "Aggiunge un passaggio di approvazione" },
          { label: "Il responsabile commerciale", implication: "L'approvazione resta dentro Sales" },
        ],
        answer: null,
      },
    ],
  },
};

/** Una domanda davvero aperta: elencare alternative sarebbe indovinare. */
export const WithoutAlternatives: Story = {
  args: {
    questions: [
      {
        question_id: "quali-eccezioni-ricorrenti",
        question: "Quali eccezioni ricorrenti gestisce oggi il team, fuori dal flusso standard?",
        severity: "non_blocking",
        options: [],
        answer: null,
      },
    ],
  },
};

/** Due strade dopo lo stesso passaggio, e nessuna fonte dice come si dividono. */
export const HowTheWorkDivides: Story = {
  args: {
    questions: [
      {
        question_id: "emettere-l-ordine-che-cosa-succede-dopo",
        question: "«Emettere l'ordine»: che cosa succede dopo?",
        severity: "non_blocking",
        affects: "Ordine dei passaggi",
        grounded_in:
          "Le fonti fanno seguire a questo punto «Avvisare il reparto» e «Attendere la conferma del fornitore», ma non dicono chiaramente se è una scelta o si fanno tutte.",
        options: [
          { label: "Se ne fa una sola", implication: "Nel diagramma diventa una scelta: ogni caso segue una strada." },
          { label: "Si fanno tutte, nello stesso periodo", implication: "Nel diagramma le attività partono insieme e il processo le aspetta tutte." },
          { label: "Una o più, secondo il caso", implication: "Nel diagramma ogni strada si segue solo quando serve." },
        ],
        answer: null,
      },
    ],
  },
};
