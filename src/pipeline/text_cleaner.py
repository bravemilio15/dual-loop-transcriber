import re


class TextCleaner:
    """
    Post-procesador de texto puro (SRP) para limpiar las transcripciones de Whisper.
    Elimina alucinaciones repetitivas, frases fantasma de silencios y normaliza el texto.
    """

    _HALLUCINATION_PATTERNS = [
        r"(?i)\bgracias por ver( el v[ií]deo| el video)?\b",
        r"(?i)\bsuscr[ií]bete( al canal| y dale like| a mi canal)?\b",
        r"(?i)\bno olvides suscribirte\b",
        r"(?i)\bdale like y suscr[ií]bete\b",
        r"(?i)\bsubt[ií]tulos por\b",
        r"(?i)\btranscripci[oó]n por\b",
        r"(?i)\btranscripci[oó]n realizada por\b",
        r"(?i)\bcomunidad de youtube\b",
        r"(?i)\btodos los derechos reservados\b",
        r"(?i)\bhasta la pr[oó]xima\b",
        r"(?i)\bnos vemos en el pr[oó]ximo v[ií]deo\b",
        r"(?i)\bnos vemos en el pr[oó]ximo video\b",
        r"(?i)\bthanks for watching\b",
        r"(?i)\bsubscribe to the channel\b",
        r"(?i)\bplease like and subscribe\b",
        r"(?i)\bsee you in the next video\b",
        r"(?i)\bamara\.org\b",
        r"^[\s.,;:!?\-_—–'\"()\[\]]+$"
    ]

    def __init__(self, min_confidence: float = -1.8):
        self.min_confidence = min_confidence

    def clean_segments(self, segments: list) -> str:
        """
        Procesa una lista de segmentos de Faster-Whisper, filtra baja certeza
        y retorna el texto concatenado y purificado.
        """
        valid_texts = []

        for seg in segments:
            text = seg.text.strip() if hasattr(seg, "text") else str(seg).strip()
            if not text:
                continue

            # 1. Filtro de confianza si el segmento contiene avg_logprob
            if hasattr(seg, "avg_logprob") and seg.avg_logprob is not None:
                if seg.avg_logprob < self.min_confidence:
                    continue

            # 2. Descartar patrones comunes de alucinación fantasma
            if self._is_hallucination(text):
                continue

            valid_texts.append(text)

        if not valid_texts:
            return ""

        raw_joined = " ".join(valid_texts)
        return self.clean_text(raw_joined)

    def clean_text(self, text: str) -> str:
        """Aplica transformaciones de normalización y deduplicación a un string de texto."""
        if not text:
            return ""

        cleaned = text.strip()

        # Descartar si el texto completo es una alucinación
        if self._is_hallucination(cleaned):
            return ""

        # Eliminar fragmentos de alucinaciones residuales embebidas
        for pattern in self._HALLUCINATION_PATTERNS[:-1]:
            cleaned = re.sub(pattern, "", cleaned).strip()

        if not cleaned:
            return ""

        # 1. Deduplicar frases o palabras repetidas consecutivamente
        cleaned = self._remove_consecutive_duplicates(cleaned)

        # 2. Normalizar espaciado antes de puntuación (ej: "hola , mundo ." -> "hola, mundo.")
        cleaned = re.sub(r'\s+([,.:;?!])', r'\1', cleaned)

        # 3. Eliminar espacios múltiples consecutivos
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()

        # 4. Asegurar capitalización de la primera letra
        if cleaned and len(cleaned) > 0:
            cleaned = cleaned[0].upper() + cleaned[1:]

        return cleaned

    def _is_hallucination(self, text: str) -> bool:
        """Verifica si el texto contiene alguna alucinación típica de silencio."""
        cleaned = text.strip()
        for pattern in self._HALLUCINATION_PATTERNS:
            if re.search(pattern, cleaned):
                return True
        return False


    @staticmethod
    def _remove_consecutive_duplicates(text: str) -> str:
        """Elimina repeticiones consecutivas de palabras o frases cortas idénticas."""
        words = text.split()
        if len(words) <= 1:
            return text

        deduped = [words[0]]
        for word in words[1:]:
            clean_prev = re.sub(r'[^\w\s]', '', deduped[-1]).lower()
            clean_curr = re.sub(r'[^\w\s]', '', word).lower()
            if clean_curr and clean_curr == clean_prev and len(clean_curr) > 2:
                continue
            deduped.append(word)

        result = " ".join(deduped)

        # Deduplicar frases repetidas con puntuación: "Gracias. Gracias." -> "Gracias."
        phrases = [p.strip() for p in re.split(r'([.!?]+)', result) if p.strip()]
        if len(phrases) >= 4:
            new_phrases = []
            i = 0
            while i < len(phrases):
                part = phrases[i]
                punct = phrases[i+1] if i+1 < len(phrases) and re.match(r'^[.!?]+$', phrases[i+1]) else ""
                full = f"{part}{punct}" if punct else part

                if new_phrases and new_phrases[-1].lower() == full.lower():
                    pass
                else:
                    new_phrases.append(full)
                i += 2 if punct else 1
            result = " ".join(new_phrases)

        return result
