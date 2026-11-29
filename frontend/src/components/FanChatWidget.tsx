import React, { useRef, useState } from "react";
import { API_BASE_URL } from "../config";
import type { PersonaMode, Language } from "../types";
import { MessageSquareText, Send, Bot, Sparkles, ChevronDown } from "lucide-react";

interface FanChatWidgetProps {
  persona: PersonaMode;
  language: Language;
}

interface ChatMessage {
  id: string;
  sender: "user" | "ai";
  text: string;
}

const QUICK_PROMPTS: Record<Language, Array<{ label: string; query: string }>> = {
  en: [
    { label: "Why it matters?", query: "Why does this tactical moment matter?" },
    { label: "Top performer?", query: "Who is the top performer right now?" },
    { label: "Live standings?", query: "What is the live Premier League table?" },
  ],
  ro: [
    { label: "De ce contează faza?", query: "De ce contează tactic acest moment?" },
    { label: "Cel mai bun jucător?", query: "Cine este cel mai bun jucător de pe teren?" },
    { label: "Clasament live?", query: "Cum arată clasamentul live în Premier League?" },
  ],
  es: [
    { label: "¿Por qué importa?", query: "¿Por qué importa tácticamente este momento?" },
    { label: "¿Mejor jugador?", query: "¿Quién es el mejor jugador del partido?" },
    { label: "¿Tabla en vivo?", query: "¿Cómo está la tabla de la Premier League?" },
  ],
};

export const FanChatWidget: React.FC<FanChatWidgetProps> = ({ persona, language }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const msgCounter = useRef(2);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "m_1",
      sender: "ai",
      text: "👋 Welcome to PitchLens AI Copilot! Ask me anything about tactical patterns, player sprint telemetry, standings, or why moments matter.",
    },
  ]);

  const sendQuestion = async (queryText: string) => {
    const trimmed = queryText.trim();
    if (!trimmed || loading) return;

    const userId = `u_${msgCounter.current++}`;
    const userMsg: ChatMessage = {
      id: userId,
      sender: "user",
      text: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const res = await fetch(`${API_BASE_URL}/api/match/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: trimmed,
          mode: persona,
          language: language,
        }),
      });
      const data = await res.json();
      const aiMsg: ChatMessage = {
        id: `ai_${msgCounter.current++}`,
        sender: "ai",
        text: data.answer,
      };
      setMessages((prev) => [...prev, aiMsg]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: `ai_${msgCounter.current++}`,
          sender: "ai",
          text: "Tactical data stream momentarily unavailable. Please retry in a moment.",
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleSend = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    await sendQuestion(input);
  };

  const prompts = QUICK_PROMPTS[language] || QUICK_PROMPTS.en;

  return (
    <div className="fixed bottom-6 right-6 z-50 flex flex-col items-end">
      {isOpen && (
        <div className="w-80 md:w-96 h-[440px] bg-[#1b0826] border-2 border-[#00FF87] rounded-3xl shadow-[0_10px_35px_rgba(0,0,0,0.9)] flex flex-col overflow-hidden mb-3 animate-in fade-in slide-in-from-bottom-5 duration-200">
          <div className="bg-[#100418] border-b border-[#38003c] p-3.5 flex items-center justify-between text-white">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-lg bg-[#00FF87] text-[#1b0826] flex items-center justify-center font-bold text-sm">
                <Bot className="w-4 h-4" />
              </div>
              <div>
                <h4 className="font-extrabold text-xs">PitchLens AI Companion</h4>
                <span className="text-[9px] text-[#00FF87] font-mono flex items-center gap-1">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#00FF87] animate-pulse" />
                  Grounded on live match feed ({language.toUpperCase()})
                </span>
              </div>
            </div>
            <button
              onClick={() => setIsOpen(false)}
              className="text-gray-400 hover:text-white p-1 rounded-full hover:bg-white/10"
            >
              <ChevronDown className="w-4 h-4" />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-3 space-y-2.5 text-xs">
            {messages.map((m) => (
              <div
                key={m.id}
                className={`flex ${m.sender === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-3 py-2 leading-relaxed ${
                    m.sender === "user"
                      ? "bg-[#FF2882] text-white rounded-br-sm"
                      : "bg-[#100418] border border-purple-900/60 text-gray-200 rounded-bl-sm"
                  }`}
                >
                  {m.text}
                </div>
              </div>
            ))}
            {loading && (
              <div className="flex justify-start">
                <div className="bg-[#100418] border border-purple-900/60 text-gray-400 rounded-2xl px-3 py-2 text-[11px] font-mono flex items-center gap-1.5">
                  <Sparkles className="w-3 h-3 text-[#00FF87] animate-spin" />
                  Consulting match intelligence...
                </div>
              </div>
            )}
          </div>

          <div className="px-3 py-1.5 bg-[#100418]/60 border-t border-purple-950 flex gap-1.5 overflow-x-auto text-[10px] text-gray-300">
            {prompts.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => sendQuestion(p.query)}
                disabled={loading}
                className="px-2 py-0.5 rounded-full bg-purple-900/40 hover:bg-purple-800 border border-purple-800 whitespace-nowrap disabled:opacity-50"
              >
                {p.label}
              </button>
            ))}
          </div>

          <form
            onSubmit={handleSend}
            className="p-2.5 bg-[#100418] border-t border-[#38003c] flex items-center gap-2"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={
                language === "ro"
                  ? "Întreabă orice despre meci..."
                  : language === "es"
                  ? "Pregunta cualquier cosa sobre el partido..."
                  : "Ask anything about the match..."
              }
              className="flex-1 bg-black/40 border border-purple-900/60 rounded-xl px-3 py-2 text-xs text-white placeholder-gray-500 focus:outline-none focus:border-[#00FF87]"
            />
            <button
              type="submit"
              disabled={loading || !input.trim()}
              className="p-2 rounded-xl bg-[#00FF87] text-[#1b0826] hover:bg-emerald-400 disabled:opacity-50 transition-colors shrink-0"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </div>
      )}

      <button
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-2 bg-gradient-to-r from-[#00FF87] to-[#04F5FF] text-[#1b0826] font-black px-4 py-3 rounded-full shadow-[0_8px_25px_rgba(0,255,135,0.4)] hover:scale-105 active:scale-95 transition-all text-xs tracking-wide"
      >
        <MessageSquareText className="w-4 h-4" />
        <span>Ask PitchLens AI</span>
      </button>
    </div>
  );
};
