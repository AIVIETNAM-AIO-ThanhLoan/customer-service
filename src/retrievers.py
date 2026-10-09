from abc import ABC, abstractmethod
import json
import unicodedata

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from tavily import TavilyClient

from src.config import settings


def fold_vi(text: str) -> str:
    """Chữ thường, bỏ dấu tiếng Việt: 'phí ship' và 'phi ship' thành cùng một dạng."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


class BaseRetriever(ABC):

    @abstractmethod
    def search(self, query: str) -> dict:
        pass


class InternalRetriever(BaseRetriever):

    def __init__(self):
        self.threshold = settings.CONFIDENCE_THRESHOLD

        with open(settings.DATA_FAQ_PATH, "r", encoding="utf-8") as f:
            faq = json.load(f)["faq"]

        # Mỗi câu hỏi (gốc + câu tương tự) là một điểm tìm kiếm, trỏ về mục FAQ của nó
        self.questions = []
        self.faq_items = []
        for item in faq:
            for q in [item["cau_hoi"], *item["cau_hoi_tuong_tu"]]:
                self.questions.append(q)
                self.faq_items.append(item)

        self.vectorizer = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True
        )
        self.matrix = self.vectorizer.fit_transform(
            [fold_vi(q) for q in self.questions]
        )

    def search(self, query: str) -> dict:
        query_vec = self.vectorizer.transform([fold_vi(query)])
        scores = cosine_similarity(query_vec, self.matrix)[0]
        best_idx = scores.argmax()
        best_score = float(scores[best_idx])

        if best_score >= self.threshold:
            return {
                "matched": True,
                "context": self.faq_items[best_idx]["tra_loi"],
                "confidence": round(best_score, 3),
            }

        return {"matched": False, "context": "", "confidence": round(best_score, 3)}


class ExternalRetriever(BaseRetriever):

    def __init__(self):
        self.tavily = (
            TavilyClient(api_key=settings.TAVILY_API_KEY)
            if settings.TAVILY_API_KEY
            else None
        )

    def search(self, query: str) -> dict:
        if not self.tavily:
            return {"matched": False, "error": "Thiếu TAVILY_API_KEY trong .env"}

        try:
            res = self.tavily.search(query=query, max_results=3)
            results = res.get("results", [])
            if not results:
                return {"matched": False, "error": "Không có kết quả web"}

            context = "\n".join([f"- {r['content']}" for r in results])
            return {"matched": True, "context": context, "confidence": None}
        except Exception as e:
            return {"matched": False, "error": str(e)}