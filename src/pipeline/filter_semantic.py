"""Stage 2: Semantic embedding similarity filter using local SentenceTransformers."""
import hashlib
import json
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional
import numpy as np

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "embeddings_cache"

class SemanticFilter:
    """Computes semantic similarity against user profile and buyer problem anchors."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        self.model_name = model_name
        self._model = None
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

        # Profile anchor text strictly based on CV truth
        self.profile_anchor = (
            "Backend-focused full stack developer specialized in Node.js, Express, TypeScript, "
            "React.js, Next.js, REST APIs, MySQL, MongoDB, SQL, Sequelize, Stripe payment integration, "
            "authentication, JWT, Google OAuth, RBAC, admin panels, dashboards, database design, "
            "and transactional business applications."
        )

        # Business pain anchors
        self.pain_anchors = [
            "Need developer to build backend REST APIs, database schema, and custom admin panel",
            "Integrating Stripe payments, subscription management, and user authentication",
            "Building custom business web application with React frontend and Node backend",
            "Database design, SQL optimization, and connecting third party API integrations",
            "Hiring full stack Node.js and React engineer for web app development"
        ]

    def _get_model(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(self.model_name)
            except Exception as e:
                logger.error(f"Failed to load SentenceTransformer ({self.model_name}): {e}")
                self._model = False
        return self._model if self._model is not False else None

    def _hash_text(self, text: str) -> str:
        return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()

    def get_embedding(self, text: str) -> Optional[np.ndarray]:
        """Compute or retrieve cached embedding vector."""
        if not text.strip():
            return None

        h = self._hash_text(text)
        cache_file = CACHE_DIR / f"{h}.npy"
        if cache_file.exists():
            try:
                return np.load(str(cache_file))
            except Exception:
                pass

        model = self._get_model()
        if model is None:
            return None

        emb = model.encode(text, convert_to_numpy=True, normalize_embeddings=True)
        try:
            np.save(str(cache_file), emb)
        except Exception:
            pass
        return emb

    def compute_similarity(self, text: str) -> float:
        """Returns maximum cosine similarity score against profile or pain anchors."""
        model = self._get_model()
        if model is None:
            # Fallback score if model is loading or unavailable
            return 0.5

        text_emb = self.get_embedding(text)
        if text_emb is None:
            return 0.0

        profile_emb = self.get_embedding(self.profile_anchor)
        if profile_emb is None:
            return 0.0

        # Cosine similarity for normalized vectors is simply dot product
        profile_sim = float(np.dot(text_emb, profile_emb))

        pain_sims = []
        for anchor in self.pain_anchors:
            a_emb = self.get_embedding(anchor)
            if a_emb is not None:
                pain_sims.append(float(np.dot(text_emb, a_emb)))

        max_pain_sim = max(pain_sims) if pain_sims else 0.0
        return max(profile_sim, max_pain_sim)
