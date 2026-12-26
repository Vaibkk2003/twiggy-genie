"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ChatMessage } from "@/lib/types";
import { VOICE_ERRORS, detectLang, listen, speak, stopSpeaking, type VoiceLang } from "@/lib/voice";
import { Markdown } from "./bits";
import { PreviewCard } from "./PreviewCard";
import { useActions } from "./actions";

type Phase = "listening" | "thinking" | "speaking" | "paused";

const TEXT = {
  "en-IN": {
    hello: "Hi, I'm Genie! What are you in the mood for?", wait: "Let me check that for you.", error: "Sorry, something went wrong. Could you say that again?",
    listening: "I'm listening", thinking: "Let me think…", speaking: "Tap to interrupt", paused: "Tap to talk", name: "English",
  },
  "hi-IN": {
    hello: "नमस्ते! आज क्या खाने का मन है?", wait: "एक सेकंड।", error: "माफ़ कीजिए, कुछ गड़बड़ हो गई। एक बार फिर बोलिए।",
    listening: "सुन रही हूँ", thinking: "एक सेकंड…", speaking: "रोकने के लिए टैप करें", paused: "बोलने के लिए टैप करें", name: "हिन्दी",
  },
} as const;

const GOODBYE = /^(bye|bye bye|goodbye|stop|exit|close|that's all|band karo|बंद करो|बाय|बस)[.!]?$/i;

/** Hands-free conversation: greet, listen, answer, listen again. Confirming an order by voice passes the
 *  same server-side check as typing it. */
export function VoiceMode({ messages, onClose }: { messages: ChatMessage[]; onClose: () => void }) {
  const { send, busy, preview } = useActions();
  const [phase, setPhase] = useState<Phase>("speaking");
  const [lang, setLang] = useState<VoiceLang>("en-IN");
  const [heard, setHeard] = useState("");
  const [reply, setReply] = useState("");
  const [error, setError] = useState<string | null>(null);
  const langRef = useRef<VoiceLang>("en-IN");
  const cancel = useRef<() => void>(() => {}); // stops whatever is happening now: listening or speaking
  const silences = useRef(0);
  const orb = useRef<HTMLButtonElement>(null);
  const live = useRef({ send, onClose });
  useEffect(() => { live.current = { send, onClose }; });

  // A small kick on every word heard or spoken, so the orb moves with the conversation.
  const pulse = useCallback(() => {
    orb.current?.animate([{ scale: 1 }, { scale: 1.07 }, { scale: 1 }], { duration: 320, easing: "ease-out" });
  }, []);

  const switchLang = useCallback((l: VoiceLang) => { langRef.current = l; setLang(l); }, []);

  const startListening = useCallback(() => {
    cancel.current();
    stopSpeaking(); // never transcribe Genie's own voice
    setHeard(""); setError(null); setPhase("listening");
    cancel.current = listen(langRef.current, (t) => { setHeard(t); pulse(); }, (text, err) => {
      if (text) {
        silences.current = 0;
        if (GOODBYE.test(text)) return live.current.onClose();
        switchLang(detectLang(text, langRef.current));
        setReply("");
        setPhase("thinking");
        live.current.send(text, true);
      } else if (err && VOICE_ERRORS[err]) {
        setError(VOICE_ERRORS[err]);
        setPhase("paused");
      } else if (++silences.current < 2) startListening();
      else setPhase("paused"); // don't keep the microphone open for someone who left
    });
  }, [pulse, switchLang]);

  const say = useCallback((text: string) => {
    cancel.current();
    setReply(text);
    setPhase("speaking");
    cancel.current = speak(text, startListening, pulse);
  }, [startListening, pulse]);

  useEffect(() => {
    window.speechSynthesis.getVoices(); // starts loading the voice list
    say(TEXT["en-IN"].hello);
    orb.current?.focus();
    return () => { cancel.current(); stopSpeaking(); };
  }, [say]);

  // Genie finished a turn (started by voice or by the Confirm button): read it out, then listen again.
  const wasBusy = useRef(busy);
  useEffect(() => {
    if (busy && !wasBusy.current) {
      cancel.current();
      setPhase("thinking");
    } else if (!busy && wasBusy.current) {
      const last = messages[messages.length - 1];
      const text = last?.parts.map((p) => (p.kind === "text" ? p.text : "")).join("\n").trim();
      say(last?.error || !text ? TEXT[langRef.current].error : text);
    }
    wasBusy.current = busy;
  }, [busy, messages, say]);

  // Searching takes a few seconds: say so instead of leaving a silence.
  useEffect(() => {
    if (phase !== "thinking") return;
    const t = setTimeout(() => { cancel.current = speak(TEXT[langRef.current].wait, () => {}, pulse); }, 1800);
    return () => clearTimeout(t);
  }, [phase, pulse]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") live.current.onClose(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  const t = TEXT[lang];
  return (
    <div className={preview ? "voice voice-compact" : "voice"} role="dialog" aria-modal="true" aria-label="Talk to Genie">
      <div className="voice-top">
        <button className="voice-lang" disabled={phase === "thinking"} title="Switches by itself when you change language. Tap to change it now."
          onClick={() => { silences.current = 0; switchLang(lang === "en-IN" ? "hi-IN" : "en-IN"); startListening(); }}>
          {t.name}
        </button>
        <button className="voice-close" onClick={onClose} aria-label="End voice conversation">×</button>
      </div>

      <div className="voice-main">
        <button ref={orb} className={`orb orb-${phase}`} aria-label={phase === "listening" ? "Listening" : t[phase]}
          onClick={() => { if (phase !== "thinking") { silences.current = 0; startListening(); } }}>
          <span className="orb-ring" /><span className="orb-ring orb-ring-2" />
          <span className="orb-core"><span className="orb-swirl" /><span className="orb-swirl orb-swirl-2" /></span>
          <span className="orb-mark" aria-hidden>✦</span>
        </button>
        <div className="voice-state" role="status">{t[phase]}</div>
        <div className="voice-caption">
          {error ? <p className="voice-error" role="alert">{error}</p>
            : phase === "listening" || phase === "thinking" ? <p className="voice-heard">{heard || "…"}</p>
            : <Markdown text={reply} />}
        </div>
      </div>

      {preview && <div className="voice-preview"><PreviewCard p={preview} /></div>}
    </div>
  );
}
