import { useCallback, useEffect, useRef, useState } from "react";

export type SpeechStatus = "idle" | "speaking" | "paused";

interface SpeechReaderOptions {
  text: string;
}

interface SpeechReader {
  supported: boolean;
  status: SpeechStatus;
  rate: number;
  voiceURI: string;
  voices: SpeechSynthesisVoice[];
  error: string;
  setRate: (rate: number) => void;
  setVoiceURI: (uri: string) => void;
  start: (text?: string) => void;
  pause: () => void;
  resume: () => void;
  stop: () => void;
}

/** Split long manuscript text into sentence-sized utterances for steady playback. */
export function splitSpeechChunks(text: string, maxChars = 180): string[] {
  const normalized = text.replace(/\r\n/g, "\n").trim();
  if (!normalized) return [];
  const sentences = normalized.match(/[^。！？!?；;\n]+[。！？!?；;]?|\n/g) ?? [normalized];
  const chunks: string[] = [];
  let current = "";
  for (const raw of sentences) {
    const sentence = raw.trim();
    if (!sentence) continue;
    if ((current + sentence).length <= maxChars) {
      current += sentence;
    } else {
      if (current) chunks.push(current);
      if (sentence.length <= maxChars) {
        current = sentence;
      } else {
        for (let i = 0; i < sentence.length; i += maxChars) {
          chunks.push(sentence.slice(i, i + maxChars));
        }
        current = "";
      }
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

/** Browser SpeechSynthesis reader used by the editor's TTS proofreading toolbar. */
export function useSpeechReader({ text }: SpeechReaderOptions): SpeechReader {
  const supported = typeof window !== "undefined"
    && "speechSynthesis" in window
    && typeof SpeechSynthesisUtterance !== "undefined";
  const [status, setStatus] = useState<SpeechStatus>("idle");
  const [rate, setRateState] = useState(1);
  const [voiceURI, setVoiceURIState] = useState("");
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [error, setError] = useState("");
  const generation = useRef(0);
  const activeUtterance = useRef<SpeechSynthesisUtterance | null>(null);

  useEffect(() => {
    if (!supported) return;
    const synth = window.speechSynthesis;
    const refresh = () => {
      const next = synth.getVoices();
      setVoices(next);
      if (!voiceURI && next.length) {
        const chinese = next.find((voice) => voice.lang.toLowerCase().startsWith("zh"));
        setVoiceURIState((chinese ?? next[0]).voiceURI);
      }
    };
    refresh();
    synth.addEventListener?.("voiceschanged", refresh);
    return () => synth.removeEventListener?.("voiceschanged", refresh);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [supported]);

  const stop = useCallback(() => {
    generation.current += 1;
    if (supported) {
      try { window.speechSynthesis.cancel(); } catch { /* noop */ }
    }
    activeUtterance.current = null;
    setStatus("idle");
  }, [supported]);

  useEffect(() => () => {
    if (!supported) return;
    try { window.speechSynthesis.cancel(); } catch { /* noop */ }
  }, [supported]);

  const start = useCallback((overrideText?: string) => {
    if (!supported) {
      setError("当前环境不支持系统朗读。");
      return;
    }
    const chunks = splitSpeechChunks(overrideText ?? text);
    if (chunks.length === 0) {
      setError("没有可朗读的正文。");
      return;
    }
    setError("");
    const synth = window.speechSynthesis;
    try { synth.cancel(); } catch { /* noop */ }
    const run = ++generation.current;
    let index = 0;
    const speakNext = () => {
      if (run !== generation.current || index >= chunks.length) {
        if (run === generation.current) setStatus("idle");
        return;
      }
      const utterance = new SpeechSynthesisUtterance(chunks[index]);
      index += 1;
      utterance.lang = "zh-CN";
      utterance.rate = rate;
      const voice = voices.find((item) => item.voiceURI === voiceURI);
      if (voice) utterance.voice = voice;
      utterance.onend = () => {
        if (run === generation.current) speakNext();
      };
      utterance.onerror = () => {
        if (run !== generation.current) return;
        setError("系统朗读中断，请重试。");
        setStatus("idle");
      };
      activeUtterance.current = utterance;
      setStatus("speaking");
      synth.speak(utterance);
    };
    speakNext();
  }, [rate, supported, text, voiceURI, voices]);

  const pause = useCallback(() => {
    if (!supported || status !== "speaking") return;
    try { window.speechSynthesis.pause(); setStatus("paused"); } catch { /* noop */ }
  }, [status, supported]);

  const resume = useCallback(() => {
    if (!supported || status !== "paused") return;
    try { window.speechSynthesis.resume(); setStatus("speaking"); } catch { /* noop */ }
  }, [status, supported]);

  const setRate = useCallback((next: number) => {
    setRateState(Math.max(0.5, Math.min(2, next)));
  }, []);

  const setVoiceURI = useCallback((next: string) => {
    setVoiceURIState(next);
  }, []);

  return {
    supported, status, rate, voiceURI, voices, error,
    setRate, setVoiceURI, start, pause, resume, stop,
  };
}