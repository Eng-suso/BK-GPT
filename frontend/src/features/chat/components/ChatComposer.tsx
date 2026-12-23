import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowUp,
  Check,
  FileSpreadsheet,
  FileText,
  GitBranch,
  Loader2,
  Mic,
  Paperclip,
  Plus,
  Presentation,
  Square,
  Upload,
  Workflow,
  X,
} from "lucide-react";

import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "@/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/ui/dropdown-menu";
import { noteActivity } from "@/lib/idle";
import { cn } from "@/lib/utils";
import { API_BASE } from "../../../lib/api";
import { websocketAuthMessage } from "../../../lib/security";
import {
  MAX_CHAT_ATTACHMENTS,
  chatAttachmentKey,
  type ChatAttachment,
  type ChatAttachmentKind,
  type ChatAutonomy,
  type ChatPosture,
  type ReasoningEffort,
} from "../../../contracts/chat";
import type { ChatScope } from "../chatScope";
import {
  COMPOSER_UPLOAD_ACCEPT,
  useComposerUploads,
  type UploadDestination,
} from "../hooks/useComposerUploads";
import { SourceCardMenu } from "./SourceCardMenu";
import { UploadDestinationDialog } from "./UploadDestinationDialog";
import { AttachmentPicker } from "./AttachmentPicker";
import { AutonomySelector, PostureSelector, ReasoningSelector } from "./TurnControls";
import { micErrorKey } from "../lib/micError";

interface ChatComposerProps {
  scope: ChatScope;
  posture: ChatPosture;
  onPostureChange: (posture: ChatPosture) => void;
  detectedPosture: string | null;
  autonomy: ChatAutonomy;
  onAutonomyChange: (autonomy: ChatAutonomy) => void;
  reasoningEffort: ReasoningEffort;
  onReasoningEffortChange: (effort: ReasoningEffort) => void;
  isBusy?: boolean;
  /** Ferma il turno in corso. Assente quando non c'e' niente da fermare. */
  onStop?: () => void;
  onSubmit?: (message: string, attachments: ChatAttachment[]) => void;
  onTranscribeAudio?: (file: File) => Promise<string>;
  onAttach?: () => void;
  onVoice?: () => void;
}

const LIVE_TRANSCRIPTION_SAMPLE_RATE = 24000;

/**
 * Capture runs on the audio thread, not the main one.
 *
 * `ScriptProcessorNode` --- what this replaced --- fires on the main thread, so
 * a busy render drops whole blocks and the interview comes back with words
 * chewed in half. The worklet keeps capturing regardless and hands finished
 * chunks over the port.
 *
 * It is inlined as a Blob rather than a separate asset because it has to load
 * from the same origin as the page, and a bundled worklet URL is one more build
 * step to keep correct for the sake of twenty lines.
 */
const LIVE_CAPTURE_WORKLET = `
class LiveCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.chunk = new Float32Array(2048);
    this.offset = 0;
  }

  process(inputs) {
    const input = inputs[0] && inputs[0][0];
    if (!input) return true;

    for (let i = 0; i < input.length; i += 1) {
      this.chunk[this.offset] = input[i];
      this.offset += 1;

      if (this.offset === this.chunk.length) {
        this.port.postMessage(this.chunk.slice(0));
        this.offset = 0;
      }
    }

    return true;
  }
}

registerProcessor("live-capture", LiveCaptureProcessor);
`;

/**
 * Builds the WebSocket URL for live audio transcription without credentials.
 *
 * @returns The WebSocket URL for the live transcription endpoint.
 */
function buildLiveTranscriptionUrl(): string {
  const baseUrl = API_BASE || window.location.origin;
  const url = new URL(baseUrl, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = "/v1/audio/live-transcription";
  url.search = "";
  url.hash = "";
  return url.toString();
}

function downsampleBuffer(buffer: Float32Array, inputRate: number, outputRate: number): Float32Array {
  if (outputRate === inputRate) return buffer;

  const sampleRateRatio = inputRate / outputRate;
  const newLength = Math.round(buffer.length / sampleRateRatio);
  const result = new Float32Array(newLength);
  let offsetResult = 0;
  let offsetBuffer = 0;

  while (offsetResult < result.length) {
    const nextOffsetBuffer = Math.round((offsetResult + 1) * sampleRateRatio);
    let accum = 0;
    let count = 0;

    for (let i = offsetBuffer; i < nextOffsetBuffer && i < buffer.length; i += 1) {
      accum += buffer[i];
      count += 1;
    }

    result[offsetResult] = count > 0 ? accum / count : 0;
    offsetResult += 1;
    offsetBuffer = nextOffsetBuffer;
  }

  return result;
}

function floatTo16BitPcm(input: Float32Array): Uint8Array {
  const output = new Uint8Array(input.length * 2);
  const view = new DataView(output.buffer);

  for (let i = 0; i < input.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, input[i]));
    view.setInt16(i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  }

  return output;
}

function bytesToBase64(bytes: Uint8Array): string {
  let binary = "";

  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }

  return btoa(binary);
}

/**
 * Formats a duration as minutes and seconds.
 *
 * @param totalSeconds - The duration in seconds
 * @returns The duration formatted as `MM:SS`
 */
function formatDuration(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60).toString().padStart(2, "0");
  const seconds = Math.floor(totalSeconds % 60).toString().padStart(2, "0");
  return `${minutes}:${seconds}`;
}

const ATTACHMENT_ICONS: Record<ChatAttachmentKind, React.ReactNode> = {
  source: <FileText aria-hidden="true" />,
  process: <Workflow aria-hidden="true" />,
  simulation_run: <GitBranch aria-hidden="true" />,
  note: <Paperclip aria-hidden="true" />,
};

/** L'icona di una fonte caricata, dal tipo di file: si riconosce a colpo d'occhio. */
function sourceIcon(label: string): React.ReactNode {
  const extension = label.split(".").pop()?.toLowerCase() ?? "";
  if (extension === "xlsx" || extension === "csv") return <FileSpreadsheet aria-hidden="true" />;
  if (extension === "pptx") return <Presentation aria-hidden="true" />;
  return <FileText aria-hidden="true" />;
}

const ATTACHMENT_MENU: ChatAttachmentKind[] = [
  "source",
  "process",
  "simulation_run",
  "note",
];

export const ChatComposer: React.FC<ChatComposerProps> = ({
  scope,
  posture,
  onPostureChange,
  detectedPosture,
  autonomy,
  onAutonomyChange,
  reasoningEffort,
  onReasoningEffortChange,
  isBusy = false,
  onStop,
  onSubmit,
  onTranscribeAudio,
  onAttach,
  onVoice,
}) => {
  const { t } = useTranslation("chat");
  const [value, setValue] = useState("");
  const [isRecording, setIsRecording] = useState(false);
  const [isLiveConnected, setIsLiveConnected] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [audioStatus, setAudioStatus] = useState("");
  const [liveTranscript, setLiveTranscript] = useState("");
  const [finalTranscript, setFinalTranscript] = useState("");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [attachments, setAttachments] = useState<ChatAttachment[]>([]);
  const [pickerKind, setPickerKind] = useState<ChatAttachmentKind | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const sourceFileInputRef = useRef<HTMLInputElement>(null);
  // Solo nella chat del consulente: dove vanno i file, scelto prima di caricare.
  const [destination, setDestination] = useState<UploadDestination | null>(null);
  const [isChoosingDestination, setIsChoosingDestination] = useState(false);
  const hasSourceAttachments = attachments.some((attachment) => attachment.kind === "source");
  const uploads = useComposerUploads(scope, hasSourceAttachments, destination);
  const addAttachment = (attachment: ChatAttachment) =>
    setAttachments((prev) =>
      prev.some((item) => chatAttachmentKey(item) === chatAttachmentKey(attachment))
        ? prev
        : [...prev, attachment].slice(0, MAX_CHAT_ATTACHMENTS),
    );
  // Un file in caricamento occupa gia' il suo posto: a lettura finita diventa
  // un allegato, e il turno ne accetta al massimo MAX_CHAT_ATTACHMENTS.
  const freeSlots =
    MAX_CHAT_ATTACHMENTS -
    attachments.length -
    uploads.inFlight.filter((upload) => !upload.error).length;
  // Un file scelto ma non ancora caricato non e' ancora un allegato: partire
  // adesso manderebbe il messaggio senza il file.
  const uploading = uploads.inFlight.some((upload) => !upload.error);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  // Una registrazione rifiutata all'apertura (ore finite) non si carica: non
  // c'e' niente da trascrivere, e il caricamento sarebbe rifiutato anche lui.
  const discardRecordingRef = useRef(false);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<AudioWorkletNode | ScriptProcessorNode | null>(null);
  const workletUrlRef = useRef<string | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const websocketRef = useRef<WebSocket | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const liveTranscriptRef = useRef("");
  const liveCommittedTranscriptRef = useRef("");
  const liveDeltaByItemRef = useRef<Map<string, string>>(new Map());
  const timerRef = useRef<number | null>(null);
  const startedAtRef = useRef<number | null>(null);
  // Mentre l'agente lavora la riga resta scrivibile: quello che si scrive va in
  // coda al turno. Bloccarla costringeva ad aspettare la fine per aggiungere un
  // dettaglio che serviva subito.
  const isLocked = isTranscribing;

  const autoGrow = () => {
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.height = `${Math.min(160, textareaRef.current.scrollHeight)}px`;
    }
  };

  const cleanupLiveAudio = () => {
    processorRef.current?.disconnect();
    sourceRef.current?.disconnect();
    void audioContextRef.current?.close();
    if (workletUrlRef.current) {
      URL.revokeObjectURL(workletUrlRef.current);
      workletUrlRef.current = null;
    }
    processorRef.current = null;
    sourceRef.current = null;
    audioContextRef.current = null;
  };

  const stopMediaStream = () => {
    mediaStreamRef.current?.getTracks().forEach((track) => track.stop());
    mediaStreamRef.current = null;
  };

  const cleanupTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  const closeLiveSocket = () => {
    const ws = websocketRef.current;

    if (ws && ws.readyState === WebSocket.OPEN) {
      // No explicit commit: server VAD owns the buffer now and the API rejects
      // a manual one. The trailing utterance closes on its own silence.
      ws.send(JSON.stringify({ type: "close" }));
    }

    websocketRef.current = null;
    setIsLiveConnected(false);
  };

  useEffect(() => {
    return () => {
      cleanupTimer();
      cleanupLiveAudio();
      closeLiveSocket();
      stopMediaStream();
    };
  }, []);

  const handleChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setValue(e.target.value);
    autoGrow();
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleSubmit = (e?: React.FormEvent) => {
    e?.preventDefault();
    const content = value.trim();
    if (!content || isLocked || isRecording || uploading) return;
    setValue("");
    setAudioStatus("");
    setFinalTranscript("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
    const sent = attachments;
    setAttachments([]);
    // Partito il messaggio, i file allegati sono suoi: non si scartano piu'.
    uploads.keepAll();
    onSubmit?.(content, sent);
  };

  const appendTranscription = (text: string) => {
    const cleanText = text.trim();
    if (!cleanText) return;

    setValue((prev) => {
      const separator = prev.trim() ? "\n\n" : "";
      return `${prev}${separator}${cleanText}`;
    });
    requestAnimationFrame(autoGrow);
  };

  const handleAudioFile = async (file: File | null) => {
    if (!file || isLocked || !onTranscribeAudio) return;

    setIsTranscribing(true);
    setAudioStatus(t("composer.audio.transcribing"));

    try {
      const text = await onTranscribeAudio(file);
      setFinalTranscript(text);
      appendTranscription(text);
      setAudioStatus(t(text ? "composer.audio.ready" : "composer.audio.noSpeech"));
    } catch (err) {
      console.error(err);
      // The diarized pass is the transcript of record, but losing an interview
      // because it failed is worse than keeping the live draft without speaker
      // labels. The consultant is told which one they are holding.
      const draft = liveTranscriptRef.current.trim();

      if (draft) {
        setFinalTranscript(draft);
        appendTranscription(draft);
        setAudioStatus(t("composer.audio.speakersFailed"));
      } else {
        setAudioStatus(t("composer.audio.failed"));
      }
    } finally {
      setIsTranscribing(false);
    }
  };

  const startElapsedTimer = () => {
    startedAtRef.current = Date.now();
    setElapsedSeconds(0);
    cleanupTimer();
    timerRef.current = window.setInterval(() => {
      if (startedAtRef.current) {
        // Durante un'intervista nessuno tocca il mouse: la sessione resta aperta.
        noteActivity();
        setElapsedSeconds(Math.floor((Date.now() - startedAtRef.current) / 1000));
      }
    }, 500);
  };

  const startLivePcmStreaming = async (stream: MediaStream, ws: WebSocket) => {
    const win = window as unknown as { webkitAudioContext?: typeof AudioContext };
    const AudioContextCtor = window.AudioContext || win.webkitAudioContext;
    // Asking for the target rate lets the browser resample natively; where the
    // hint is ignored, `downsampleBuffer` below still corrects the difference.
    const audioContext = new AudioContextCtor({ sampleRate: LIVE_TRANSCRIPTION_SAMPLE_RATE });
    const source = audioContext.createMediaStreamSource(stream);

    audioContextRef.current = audioContext;
    sourceRef.current = source;

    const sendFrames = (input: Float32Array) => {
      if (ws.readyState !== WebSocket.OPEN) return;

      const downsampled = downsampleBuffer(input, audioContext.sampleRate, LIVE_TRANSCRIPTION_SAMPLE_RATE);
      const pcm16 = floatTo16BitPcm(downsampled);

      ws.send(JSON.stringify({ type: "audio", audio: bytesToBase64(pcm16) }));
    };

    if (audioContext.audioWorklet) {
      const workletUrl = URL.createObjectURL(
        new Blob([LIVE_CAPTURE_WORKLET], { type: "application/javascript" }),
      );
      workletUrlRef.current = workletUrl;

      await audioContext.audioWorklet.addModule(workletUrl);

      const node = new AudioWorkletNode(audioContext, "live-capture");
      node.port.onmessage = (event: MessageEvent<Float32Array>) => sendFrames(event.data);

      // The graph only renders what reaches the destination, so the node has to
      // be connected --- through a silent gain, because routing a microphone to
      // the speakers is how you get feedback howl on a laptop with no headset.
      const silence = audioContext.createGain();
      silence.gain.value = 0;

      source.connect(node);
      node.connect(silence);
      silence.connect(audioContext.destination);

      processorRef.current = node;
      return;
    }

    // Safari without AudioWorklet. Same capture, on the main thread, with the
    // block drops that come with it.
    const processor = audioContext.createScriptProcessor(4096, 1, 1);
    processor.onaudioprocess = (event) => sendFrames(event.inputBuffer.getChannelData(0));
    source.connect(processor);
    processor.connect(audioContext.destination);
    processorRef.current = processor;
  };

  const finalizeRecording = () => {
    cleanupLiveAudio();
    cleanupTimer();
    stopMediaStream();
    closeLiveSocket();
    setIsRecording(false);
    setAudioStatus(t("composer.audio.finalizing"));
  };

  const stopRecording = () => {
    const recorder = mediaRecorderRef.current;
    if (!recorder || recorder.state === "inactive") return;

    finalizeRecording();
    recorder.stop();
  };

  const startRecording = async () => {
    if (!onTranscribeAudio) {
      onVoice?.();
      return;
    }

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setAudioStatus(t("composer.audio.unsupported"));
      return;
    }

    try {
      setAudioStatus(t("composer.audio.connecting"));
      setLiveTranscript("");
      setFinalTranscript("");
      liveTranscriptRef.current = "";
      liveCommittedTranscriptRef.current = "";
      liveDeltaByItemRef.current = new Map();

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      const ws = new WebSocket(buildLiveTranscriptionUrl());

      mediaStreamRef.current = stream;
      websocketRef.current = ws;

      ws.onopen = () => {
        ws.send(websocketAuthMessage());
        setIsLiveConnected(true);
        setIsRecording(true);
        setAudioStatus(t("composer.audio.liveActive"));
        startElapsedTimer();
        startLivePcmStreaming(stream, ws).catch((err) => {
          // Capture failed to start. The recording itself keeps going, so the
          // interview still gets its diarized pass on stop --- only the live
          // draft is missing.
          console.error(err);
          setAudioStatus(t("composer.audio.liveUnavailable"));
        });
      };

      ws.onmessage = (event) => {
        const message = JSON.parse(event.data);

        if (message.type === "ready") {
          setIsLiveConnected(true);
        }

        if (message.type === "delta") {
          const itemId = message.item_id || "current";
          const currentDelta = liveDeltaByItemRef.current.get(itemId) || "";
          liveDeltaByItemRef.current.set(itemId, `${currentDelta}${message.delta || ""}`);
          const liveDraft = [
            liveCommittedTranscriptRef.current,
            ...Array.from(liveDeltaByItemRef.current.values()),
          ]
            .filter(Boolean)
            .join("\n")
            .trim();
          liveTranscriptRef.current = liveDraft;
          setLiveTranscript(liveDraft);
        }

        if (message.type === "completed") {
          // A completed item with an empty transcript was dropped by the backend
          // language guard. Its provisional deltas must still go, or they stay
          // on screen forever as text nobody said.
          const itemId = message.item_id || "current";
          const transcript = String(message.transcript || "").trim();
          liveDeltaByItemRef.current.delete(itemId);
          if (transcript) {
            liveCommittedTranscriptRef.current = `${liveCommittedTranscriptRef.current.trim()}\n${transcript}`.trim();
          }
          const liveDraft = [
            liveCommittedTranscriptRef.current,
            ...Array.from(liveDeltaByItemRef.current.values()),
          ]
            .filter(Boolean)
            .join("\n")
            .trim();
          liveTranscriptRef.current = liveDraft;
          setLiveTranscript(liveDraft);
        }

        if (message.type === "error") {
          if (message.code === "usage_limit_reached") {
            // Ore di registrazione finite: il microfono si spegne subito, invece
            // di registrare un'intervista che poi nessuno potrebbe trascrivere.
            discardRecordingRef.current = true;
            stopRecording();
          } else if (message.code === "usage_limit_cut") {
            // Il tetto e' arrivato durante la registrazione: si chiude come un
            // arresto normale, e il file parte per la trascrizione con i nomi.
            stopRecording();
          }
          setAudioStatus(message.detail || t("composer.audio.liveError"));
        }
      };

      ws.onerror = () => {
        setAudioStatus(t("composer.audio.connectionFailed"));
      };

      ws.onclose = () => {
        setIsLiveConnected(false);
      };

      const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
          ? "audio/webm"
          : "";
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);

      mediaRecorderRef.current = recorder;
      audioChunksRef.current = [];

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data);
        }
      };

      recorder.onstop = () => {
        if (discardRecordingRef.current) {
          discardRecordingRef.current = false;
          audioChunksRef.current = [];
          return;
        }
        const type = mimeType || "audio/webm";
        const blob = new Blob(audioChunksRef.current, { type });
        const file = new File([blob], `intervista-${Date.now()}.webm`, { type });
        void handleAudioFile(file);
      };

      recorder.start(1000);
    } catch (err) {
      console.error(err);
      cleanupLiveAudio();
      cleanupTimer();
      closeLiveSocket();
      stopMediaStream();
      setIsRecording(false);
      setAudioStatus(t(`composer.audio.${micErrorKey(err)}`));
    }
  };

  const handleVoiceClick = () => {
    if (isTranscribing || isBusy) return;

    if (isRecording) {
      stopRecording();
      return;
    }

    void startRecording();
  };

  const hasInterviewPanel = isRecording || isTranscribing || liveTranscript || finalTranscript;

  return (
    <div className="composer-wrap">
      {hasInterviewPanel && (
        <Dialog>
          <div className="mx-auto mb-2 flex w-full max-w-[var(--chat-measure)] flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground" role="status">
              {isRecording ? `${t("composer.recording")} · ${formatDuration(elapsedSeconds)}` : isTranscribing ? t("composer.transcribing") : t("composer.transcriptReady")}
            </span>
            <DialogTrigger asChild>
              <Button type="button" size="sm" variant="outline">{t("composer.viewTranscript")}</Button>
            </DialogTrigger>
          </div>
          <DialogContent aria-describedby={undefined} className="max-h-[85dvh] overflow-y-auto border-border sm:max-w-2xl">
            <DialogTitle>{t("composer.transcriptTitle")}</DialogTitle>
          <div className="mb-3 flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="text-sm font-semibold text-foreground">
                {isRecording ? t("composer.recording") : t("composer.transcriptReady")}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <Badge
                  variant="outline"
                  className={cn(
                    "border-warning-border bg-warning-surface text-[var(--amber-700)]",
                    isLiveConnected &&
                      "border-success-border bg-success-surface text-[var(--color-status-success)]",
                  )}
                >
                  {isRecording ? (isLiveConnected ? t("composer.recording") : t("composer.connecting")) : t("composer.transcriptReady")}
                </Badge>
                <span>{formatDuration(elapsedSeconds)}</span>
                <span>
                  {isTranscribing ? t("composer.transcribing") : ""}
                </span>
              </div>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                const text = finalTranscript || liveTranscript;
                appendTranscription(text);
              }}
              disabled={!finalTranscript && !liveTranscript}
              title={t("composer.audio.insertTitle")}
            >
              <Check />
              {t("composer.audio.insertAction")}
            </Button>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="min-w-0 overflow-hidden rounded-lg border border-border bg-muted/40">
              <div className="flex h-8 items-center border-b border-border px-3 text-2xs font-semibold uppercase tracking-[0.055em] text-muted-foreground">
                {t("composer.audio.liveHeading")}
              </div>
              <div className="h-[112px] overflow-y-auto whitespace-pre-wrap p-3 text-body-sm leading-normal text-foreground @max-[540px]/composer-wrap:h-[92px]">
                {liveTranscript ||
                  t("composer.audio.livePlaceholder")}
              </div>
            </div>
            <div className="min-w-0 overflow-hidden rounded-lg border border-[var(--green-200)] bg-[var(--green-50)]">
              <div className="flex h-8 items-center border-b border-border px-3 text-2xs font-semibold uppercase tracking-[0.055em] text-muted-foreground">
                {t("composer.audio.finalHeading")}
              </div>
              <div className="h-[112px] overflow-y-auto whitespace-pre-wrap p-3 text-body-sm leading-normal text-foreground @max-[540px]/composer-wrap:h-[92px]">
                {finalTranscript ||
                  t("composer.audio.finalPlaceholder")}
              </div>
            </div>
          </div>
          </DialogContent>
        </Dialog>
      )}

      <form className="composer-box ui-surface ui-surface-framed" onSubmit={handleSubmit}>
        <input
          ref={fileInputRef}
          type="file"
          accept="audio/*,.flac,.mp3,.mp4,.mpeg,.mpga,.m4a,.ogg,.wav,.webm"
          hidden
          onChange={(event) => {
            const file = event.target.files?.[0] || null;
            void handleAudioFile(file);
            event.target.value = "";
          }}
        />
        <input
          ref={sourceFileInputRef}
          type="file"
          accept={COMPOSER_UPLOAD_ACCEPT}
          multiple
          hidden
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []).slice(0, Math.max(freeSlots, 0));
            event.target.value = "";
            for (const file of files) {
              void uploads.uploadFile(file).then((attachment) => {
                if (attachment) addAttachment(attachment);
              });
            }
          }}
        />
        {/* Sopra il testo, non dentro un menu: quello che stai per mandare deve
            restare a vista finche' non parte, e si deve poter togliere. Un file
            caricato porta la sua icona e lo stato della lettura. */}
        {(attachments.length > 0 || uploads.inFlight.length > 0) && (
          <ul className="composer-chips" aria-label={t("attach.listLabel")}>
            {attachments.map((attachment) => {
              const status = attachment.kind === "source" ? uploads.statusOf(attachment.id) : null;
              const failure = status === "failed" ? uploads.failureOf(attachment.id) : null;
              return (
                <li key={chatAttachmentKey(attachment)} className="composer-chip">
                  <span className="composer-chip-icon">
                    {attachment.kind === "source"
                      ? sourceIcon(attachment.label)
                      : ATTACHMENT_ICONS[attachment.kind]}
                  </span>
                  <span className="composer-chip-label" title={attachment.label}>
                    {attachment.label}
                  </span>
                  {attachment.kind === "source" ? (
                    <SourceCardMenu
                      fileName={attachment.label}
                      roles={uploads.rolesOf(attachment.id)}
                      suggestion={uploads.suggestionOf(attachment.id)}
                      onApply={(roles) => void uploads.applyRoles(attachment.id, roles)}
                      disabled={uploads.isRolePending(attachment.id)}
                      onKeep={() => {
                        // Resta tra le Fonti, esce solo dal messaggio.
                        uploads.keepInSources(attachment);
                        setAttachments((prev) =>
                          prev.filter((item) => chatAttachmentKey(item) !== chatAttachmentKey(attachment)),
                        );
                      }}
                    />
                  ) : null}
                  {attachment.kind === "source" && uploads.roleFailed(attachment.id) ? (
                    <span className="composer-chip-status is-failed" role="alert">
                      {t("card.rolesFailed")}
                    </span>
                  ) : null}
                  {status ? (
                    <span
                      className={cn("composer-chip-status", `is-${status}`)}
                      role="status"
                    >
                      {status === "pending" ? <Loader2 aria-hidden="true" className="animate-spin" /> : null}
                      {t(`attach.status.${status}`)}
                      {/* Il motivo, quando c'e': "Non leggibile" da solo non dice cosa fare. */}
                      {failure ? `: ${failure}` : null}
                    </span>
                  ) : null}
                  <button
                    type="button"
                    className="composer-chip-remove"
                    aria-label={t("attach.remove", { label: attachment.label })}
                    onClick={() => {
                      uploads.forget(attachment, () => addAttachment(attachment));
                      setAttachments((prev) =>
                        prev.filter(
                          (item) =>
                            chatAttachmentKey(item) !== chatAttachmentKey(attachment),
                        ),
                      );
                    }}
                  >
                    <X aria-hidden="true" />
                  </button>
                </li>
              );
            })}
            {uploads.inFlight.map((upload) => (
              <li key={upload.tempId} className="composer-chip">
                <span className="composer-chip-icon">{sourceIcon(upload.name)}</span>
                <span className="composer-chip-label" title={upload.name}>
                  {upload.name}
                </span>
                {upload.error ? (
                  <>
                    <span className="composer-chip-status is-failed" role="alert">
                      {upload.error}
                    </span>
                    <button
                      type="button"
                      className="composer-chip-remove"
                      aria-label={t("attach.dismissFailed")}
                      onClick={() => uploads.dismissFailed(upload.tempId)}
                    >
                      <X aria-hidden="true" />
                    </button>
                  </>
                ) : (
                  <span className="composer-chip-status is-pending" role="status">
                    <Loader2 aria-hidden="true" className="animate-spin" />
                    {t("attach.status.uploading")}
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}

        <textarea
          ref={textareaRef}
          rows={1}
          value={value}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          placeholder={t("composer.placeholder")}
          aria-label={t("composer.placeholder")}
          disabled={isLocked}
          autoComplete="off"
          className="max-h-[180px] min-h-[42px] w-full resize-none border-none bg-transparent px-0.5 py-1 text-base leading-normal text-foreground outline-none placeholder:text-muted-foreground/90 disabled:opacity-60"
        />
        {audioStatus && (
          <div className="min-h-[18px] px-0.5 text-xs leading-normal text-muted-foreground">
            {audioStatus}
          </div>
        )}
        <div className="composer-bottom-bar">
          <div className="composer-bottom-left">
            {/* "+" apre cosa alleghi; la modalita' dice come lavora l'agente.
                Il microfono sta a destra, accanto a Invia: e' un modo di
                mandare il messaggio, non un'impostazione della riga. */}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  className="composer-add"
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  disabled={isLocked || isRecording}
                  aria-label={t("composer.addLabel")}
                  title={t("composer.addLabel")}
                >
                  <Plus />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" side="top">
                <DropdownMenuLabel>{t("composer.addHeading")}</DropdownMenuLabel>
                <DropdownMenuItem
                  disabled={freeSlots <= 0 || (!uploads.canUpload && !uploads.needsDestination)}
                  onSelect={() =>
                    uploads.canUpload
                      ? sourceFileInputRef.current?.click()
                      : setIsChoosingDestination(true)
                  }
                >
                  <Upload />
                  {destination?.label
                    ? `${t("composer.uploadFile")} · ${t("upload.destination.label", { place: destination.label })}`
                    : t("composer.uploadFile")}
                </DropdownMenuItem>
                {uploads.needsDestination && destination ? (
                  // I file gia' allegati stanno nella destinazione di prima: finche'
                  // ci sono, la destinazione non cambia.
                  <DropdownMenuItem
                    disabled={hasSourceAttachments || uploads.inFlight.length > 0}
                    onSelect={() => setIsChoosingDestination(true)}
                  >
                    {t("upload.destination.change")}
                  </DropdownMenuItem>
                ) : null}
                {ATTACHMENT_MENU.map((attachmentKind) => (
                  <DropdownMenuItem
                    key={attachmentKind}
                    disabled={freeSlots <= 0}
                    onSelect={() => setPickerKind(attachmentKind)}
                  >
                    {ATTACHMENT_ICONS[attachmentKind]}
                    {t(`attach.${attachmentKind}.menu`)}
                  </DropdownMenuItem>
                ))}
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onSelect={() => {
                    if (onTranscribeAudio) {
                      fileInputRef.current?.click();
                    } else {
                      onAttach?.();
                    }
                  }}
                >
                  <Paperclip />
                  {t("composer.audioUpload")}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            <div className="composer-preferences">
              <PostureSelector
                scopeType={scope.type}
                value={posture}
                detected={(detectedPosture as ChatPosture | null) ?? null}
                onChange={onPostureChange}
                disabled={isBusy}
              />
              <ReasoningSelector
                value={reasoningEffort}
                onChange={onReasoningEffortChange}
                disabled={isBusy}
              />
            </div>
          </div>

          <div className="composer-actions">
            {/* L'autonomia sta accanto all'invio: e' la scelta che decide cosa
                succede quando premi il pulsante. */}
            <AutonomySelector value={autonomy} onChange={onAutonomyChange} disabled={isBusy} />
            {/* In registrazione il microfono diventa Stop con il tempo a vista:
                uno stato attivo deve essere fermabile in un click. */}
            {isRecording ? (
              <Button
                className="composer-stop"
                type="button"
                variant="outline"
                size="sm"
                onClick={handleVoiceClick}
                disabled={isTranscribing}
                aria-label={t("composer.stopHint")}
                title={t("composer.stopHint")}
              >
                <Square />
                <span className="composer-recording-stop-label">{t("composer.stop")}</span>
                <span className="composer-stop-time">{formatDuration(elapsedSeconds)}</span>
              </Button>
            ) : (
              <Button
                className="composer-mic"
                type="button"
                variant="ghost"
                size="icon-sm"
                onClick={handleVoiceClick}
                disabled={isBusy || isTranscribing}
                aria-label={t("composer.interviewStart")}
                title={t("composer.interviewStart")}
              >
                <Mic />
              </Button>
            )}
            <Button
              className={cn("btn-send composer-submit-control", isBusy && "composer-agent-stop")}
              type={isBusy ? "button" : "submit"}
              variant="default"
              size="icon"
              onClick={isBusy ? onStop : undefined}
              disabled={isBusy ? !onStop : isLocked || isRecording || uploading || !value.trim()}
              aria-label={isBusy ? t("composer.stopAgent") : t("composer.send")}
              title={
                isBusy
                  ? t("composer.stopAgentHint")
                  : uploading
                    ? t("composer.waitForUploads")
                    : t("composer.sendHint")
              }
            >
              {isBusy ? <Square aria-hidden="true" /> : <ArrowUp aria-hidden="true" />}
            </Button>
          </div>
        </div>
      </form>
      {uploads.needsDestination ? (
        <UploadDestinationDialog
          // Rimontato a ogni apertura: riparte dall'ultima scelta.
          key={isChoosingDestination ? "open" : "closed"}
          open={isChoosingDestination}
          initial={destination}
          onClose={() => setIsChoosingDestination(false)}
          onConfirm={(chosen) => {
            setDestination(chosen);
            setIsChoosingDestination(false);
            sourceFileInputRef.current?.click();
          }}
        />
      ) : null}

      <AttachmentPicker
        kind={pickerKind}
        scope={scope}
        onClose={() => setPickerKind(null)}
        onPick={(attachment) => {
          setPickerKind(null);
          setAttachments((prev) =>
            prev.some((item) => chatAttachmentKey(item) === chatAttachmentKey(attachment))
              ? prev
              : [...prev, attachment].slice(0, MAX_CHAT_ATTACHMENTS),
          );
        }}
      />

      <div className="footnote mt-2 text-center text-micro text-muted-foreground">
        {t("composer.disclaimer")}
      </div>
    </div>
  );
};
