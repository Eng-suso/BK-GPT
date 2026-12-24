import { i18n } from "@/lib/i18n";
import en from "@/locales/en/chatReview.json";
import it from "@/locales/it/chatReview.json";

/**
 * I testi della revisione del piano arrivano con la revisione, non con l'ingresso.
 *
 * Chi apre Clienti o Impostazioni non rivede un piano: tenerli in `chat.json`
 * li faceva scaricare a tutti, in due lingue, prima della prima schermata. Le
 * chiavi restano `chat:review.*`. Li importa chi le usa.
 */
i18n.addResourceBundle("it", "chat", it, true, true);
i18n.addResourceBundle("en", "chat", en, true, true);
