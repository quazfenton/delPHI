"""
delPHI Oracle - Advanced Text Processing Engine
Provides NLP capabilities including embeddings, sentiment analysis, topic modeling, and content analysis
"""

import spacy
import numpy as np
from typing import List, Dict, Optional, Tuple, Any
from datetime import datetime
from collections import Counter, defaultdict
import re
import hashlib
from dataclasses import dataclass

from sentence_transformers import SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans, DBSCAN
from sklearn.decomposition import LatentDirichletAllocation
from sklearn.metrics.pairwise import cosine_similarity
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.redis_manager import redis_manager, redis_cache

@dataclass
class ProcessedText:
    """Container for processed text results"""
    original_text: str
    cleaned_text: str
    tokens: List[str]
    entities: List[Dict]
    sentiment: Dict[str, float]
    topics: List[str]
    embedding: Optional[List[float]]
    keywords: List[str]
    language: str
    readability_score: float
    text_stats: Dict[str, int]

class AdvancedTextProcessor:
    """Advanced text processing with multiple NLP techniques"""
    
    def __init__(self):
        self.embedding_model = None
        self.nlp = None
        self.sentiment_analyzer = None
        self.tfidf_vectorizer = None
        self._initialize_models()
    
    def _initialize_models(self):
        """Initialize NLP models"""
        try:
            # Load spaCy model
            self.nlp = spacy.load("en_core_web_sm")
            logger.info("spaCy model loaded")
            
            # Initialize sentiment analyzer
            self.sentiment_analyzer = SentimentIntensityAnalyzer()
            logger.info("VADER sentiment analyzer initialized")
            
            # Load embedding model
            model_name = config.processing.embedding_model
            self.embedding_model = SentenceTransformer(model_name)
            logger.info("Sentence transformer model loaded", model=model_name)
            
            # Initialize TF-IDF vectorizer
            self.tfidf_vectorizer = TfidfVectorizer(
                max_features=1000,
                stop_words='english',
                ngram_range=(1, 2),
                min_df=2,
                max_df=0.8
            )
            
        except Exception as e:
            logger.error("Failed to initialize NLP models", error=str(e))
            raise ProcessingError(f"Model initialization failed: {str(e)}")
    
    def clean_text(self, text: str) -> str:
        """Clean and normalize text"""
        if not text:
            return ""
        
        # Remove URLs
        text = re.sub(r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\\(\\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+', '', text)
        
        # Remove email addresses
        text = re.sub(r'\S+@\S+', '', text)
        
        # Remove excessive whitespace
        text = re.sub(r'\s+', ' ', text)
        
        # Remove special characters but keep basic punctuation
        text = re.sub(r'[^\w\s.,!?;:\-\'\"()]', '', text)
        
        # Normalize quotes
        text = re.sub(r'[""''`]', '"', text)
        
        return text.strip()
    
    def extract_entities(self, text: str) -> List[Dict]:
        """Extract named entities from text"""
        doc = self.nlp(text)
        entities = []
        
        for ent in doc.ents:
            entities.append({
                "text": ent.text,
                "label": ent.label_,
                "start": ent.start_char,
                "end": ent.end_char,
                "confidence": getattr(ent, 'confidence', 1.0)
            })
        
        return entities
    
    def analyze_sentiment(self, text: str) -> Dict[str, float]:
        """Analyze sentiment using VADER"""
        scores = self.sentiment_analyzer.polarity_scores(text)
        
        # Determine overall sentiment
        compound = scores['compound']
        if compound >= config.processing.sentiment_threshold:
            overall = 'positive'
        elif compound <= -config.processing.sentiment_threshold:
            overall = 'negative'
        else:
            overall = 'neutral'
        
        return {
            'positive': scores['pos'],
            'negative': scores['neg'],
            'neutral': scores['neu'],
            'compound': compound,
            'overall': overall
        }
    
    @redis_cache("embeddings", ttl=3600)
    def get_embedding(self, text: str) -> List[float]:
        """Get text embedding using sentence transformer"""
        if not text.strip():
            return [0.0] * self.embedding_model.get_sentence_embedding_dimension()
        
        try:
            embedding = self.embedding_model.encode(text, convert_to_numpy=True)
            return embedding.tolist()
        except Exception as e:
            logger.error("Embedding generation failed", error=str(e))
            return [0.0] * self.embedding_model.get_sentence_embedding_dimension()
    
    def extract_keywords(self, text: str, max_keywords: int = 10) -> List[str]:
        """Extract keywords using spaCy and TF-IDF"""
        doc = self.nlp(text)
        
        # Extract meaningful tokens
        keywords = []
        for token in doc:
            if (token.is_alpha and 
                not token.is_stop and 
                not token.is_punct and 
                len(token.text) > 2 and
                token.pos_ in ['NOUN', 'ADJ', 'VERB']):
                keywords.append(token.lemma_.lower())
        
        # Count frequency and return top keywords
        keyword_counts = Counter(keywords)
        return [word for word, count in keyword_counts.most_common(max_keywords)]
    
    def calculate_readability(self, text: str) -> float:
        """Calculate readability score (Flesch Reading Ease)"""
        if not text.strip():
            return 0.0
        
        # Count sentences, words, and syllables
        sentences = len(re.findall(r'[.!?]+', text))
        words = len(text.split())
        
        if sentences == 0 or words == 0:
            return 0.0
        
        # Simple syllable counting
        syllables = 0
        for word in text.split():
            word = word.lower().strip('.,!?;:"')
            syllable_count = max(1, len(re.findall(r'[aeiouAEIOU]', word)))
            syllables += syllable_count
        
        # Flesch Reading Ease formula
        if sentences > 0 and words > 0:
            score = 206.835 - (1.015 * (words / sentences)) - (84.6 * (syllables / words))
            return max(0, min(100, score))
        
        return 0.0
    
    def get_text_stats(self, text: str) -> Dict[str, int]:
        """Get basic text statistics"""
        return {
            'char_count': len(text),
            'word_count': len(text.split()),
            'sentence_count': len(re.findall(r'[.!?]+', text)),
            'paragraph_count': len([p for p in text.split('\n\n') if p.strip()]),
            'avg_word_length': np.mean([len(word) for word in text.split()]) if text.split() else 0
        }
    
    def detect_language(self, text: str) -> str:
        """Detect text language using spaCy"""
        try:
            doc = self.nlp(text)
            # Simple heuristic based on spaCy's language detection
            if doc.lang_:
                return doc.lang_
            return 'en'  # Default to English
        except:
            return 'en'
    
    @monitor_performance("text_processing")
    def process_text(self, text: str, include_embedding: bool = True) -> ProcessedText:
        """Process text with all available techniques"""
        if not text or not text.strip():
            raise ProcessingError("Empty text provided for processing")
        
        try:
            # Clean text
            cleaned_text = self.clean_text(text)
            
            # Tokenize
            doc = self.nlp(cleaned_text)
            tokens = [token.lemma_.lower() for token in doc if token.is_alpha and not token.is_stop]
            
            # Extract entities
            entities = self.extract_entities(cleaned_text)
            
            # Analyze sentiment
            sentiment = self.analyze_sentiment(cleaned_text)
            
            # Extract keywords
            keywords = self.extract_keywords(cleaned_text)
            
            # Get embedding if requested
            embedding = None
            if include_embedding:
                embedding = self.get_embedding(cleaned_text)
            
            # Calculate readability
            readability_score = self.calculate_readability(cleaned_text)
            
            # Get text statistics
            text_stats = self.get_text_stats(text)
            
            # Detect language
            language = self.detect_language(cleaned_text)
            
            # Simple topic extraction based on entities and keywords
            topics = []
            entity_labels = [ent['label'] for ent in entities]
            if 'PERSON' in entity_labels:
                topics.append('people')
            if 'ORG' in entity_labels:
                topics.append('organizations')
            if 'GPE' in entity_labels:
                topics.append('locations')
            
            # Add topic based on keywords
            tech_keywords = {'ai', 'technology', 'software', 'computer', 'digital', 'tech'}
            if any(kw in tech_keywords for kw in keywords):
                topics.append('technology')
            
            result = ProcessedText(
                original_text=text,
                cleaned_text=cleaned_text,
                tokens=tokens,
                entities=entities,
                sentiment=sentiment,
                topics=topics,
                embedding=embedding,
                keywords=keywords,
                language=language,
                readability_score=readability_score,
                text_stats=text_stats
            )
            
            logger.debug("Text processing completed", 
                        text_length=len(text),
                        entities_count=len(entities),
                        keywords_count=len(keywords),
                        sentiment=sentiment['overall'])
            
            return result
            
        except Exception as e:
            logger.error("Text processing failed", error=str(e))
            raise ProcessingError(f"Text processing failed: {str(e)}")

class TopicModeler:
    """Advanced topic modeling using multiple techniques"""
    
    def __init__(self):
        self.lda_model = None
        self.tfidf_vectorizer = None
        self.kmeans_model = None
        self.fitted = False
    
    def fit(self, texts: List[str], n_topics: int = None) -> Dict:
        """Fit topic models on text corpus"""
        if not texts:
            raise ProcessingError("No texts provided for topic modeling")
        
        # Determine number of topics
        if n_topics is None:
            n_topics = min(
                max(config.processing.topic_clustering["min_clusters"], len(texts) // 10),
                config.processing.topic_clustering["max_clusters"]
            )
        
        try:
            # Prepare texts
            cleaned_texts = [self._clean_for_topics(text) for text in texts]
            
            # TF-IDF vectorization
            self.tfidf_vectorizer = TfidfVectorizer(
                max_features=500,
                stop_words='english',
                ngram_range=(1, 2),
                min_df=2,
                max_df=0.8
            )
            
            tfidf_matrix = self.tfidf_vectorizer.fit_transform(cleaned_texts)
            
            # LDA topic modeling
            self.lda_model = LatentDirichletAllocation(
                n_components=n_topics,
                random_state=42,
                max_iter=100
            )
            
            lda_topics = self.lda_model.fit_transform(tfidf_matrix)
            
            # K-means clustering on TF-IDF
            self.kmeans_model = KMeans(
                n_clusters=n_topics,
                random_state=42,
                n_init=10
            )
            
            kmeans_clusters = self.kmeans_model.fit_predict(tfidf_matrix)
            
            self.fitted = True
            
            # Extract topic words
            feature_names = self.tfidf_vectorizer.get_feature_names_out()
            lda_topics_words = self._extract_lda_topics(feature_names)
            kmeans_topics_words = self._extract_kmeans_topics(feature_names)
            
            result = {
                'n_topics': n_topics,
                'lda_topics': lda_topics_words,
                'kmeans_topics': kmeans_topics_words,
                'lda_document_topics': lda_topics.tolist(),
                'kmeans_clusters': kmeans_clusters.tolist()
            }
            
            logger.info("Topic modeling completed", 
                       n_texts=len(texts),
                       n_topics=n_topics)
            
            return result
            
        except Exception as e:
            logger.error("Topic modeling failed", error=str(e))
            raise ProcessingError(f"Topic modeling failed: {str(e)}")
    
    def _clean_for_topics(self, text: str) -> str:
        """Clean text specifically for topic modeling"""
        # Remove URLs, mentions, hashtags
        text = re.sub(r'http\S+|@\w+|#\w+', '', text)
        # Remove punctuation and numbers
        text = re.sub(r'[^\w\s]', '', text)
        text = re.sub(r'\d+', '', text)
        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text)
        return text.lower().strip()
    
    def _extract_lda_topics(self, feature_names: np.ndarray, n_words: int = 10) -> List[List[str]]:
        """Extract top words for each LDA topic"""
        topics = []
        for topic_idx, topic in enumerate(self.lda_model.components_):
            top_words_idx = topic.argsort()[-n_words:][::-1]
            top_words = [feature_names[i] for i in top_words_idx]
            topics.append(top_words)
        return topics
    
    def _extract_kmeans_topics(self, feature_names: np.ndarray, n_words: int = 10) -> List[List[str]]:
        """Extract top words for each K-means cluster"""
        topics = []
        for cluster_idx in range(self.kmeans_model.n_clusters):
            center = self.kmeans_model.cluster_centers_[cluster_idx]
            top_words_idx = center.argsort()[-n_words:][::-1]
            top_words = [feature_names[i] for i in top_words_idx]
            topics.append(top_words)
        return topics
    
    def predict_topics(self, texts: List[str]) -> Dict:
        """Predict topics for new texts"""
        if not self.fitted:
            raise ProcessingError("Topic model not fitted yet")
        
        try:
            cleaned_texts = [self._clean_for_topics(text) for text in texts]
            tfidf_matrix = self.tfidf_vectorizer.transform(cleaned_texts)
            
            # LDA predictions
            lda_predictions = self.lda_model.transform(tfidf_matrix)
            
            # K-means predictions
            kmeans_predictions = self.kmeans_model.predict(tfidf_matrix)
            
            return {
                'lda_topics': lda_predictions.tolist(),
                'kmeans_clusters': kmeans_predictions.tolist()
            }
            
        except Exception as e:
            logger.error("Topic prediction failed", error=str(e))
            raise ProcessingError(f"Topic prediction failed: {str(e)}")

class ContentAnalyzer:
    """Analyze content patterns and trends"""
    
    def __init__(self):
        self.text_processor = AdvancedTextProcessor()
    
    def analyze_content_batch(self, contents: List[Dict]) -> Dict:
        """Analyze a batch of content for patterns and insights"""
        if not contents:
            return {}
        
        try:
            # Process all texts
            processed_texts = []
            for content in contents:
                text = content.get('content', '')
                if text:
                    processed = self.text_processor.process_text(text, include_embedding=False)
                    processed_texts.append(processed)
            
            if not processed_texts:
                return {}
            
            # Aggregate analysis
            analysis = {
                'total_content': len(processed_texts),
                'sentiment_distribution': self._analyze_sentiment_distribution(processed_texts),
                'top_keywords': self._get_top_keywords(processed_texts),
                'entity_analysis': self._analyze_entities(processed_texts),
                'language_distribution': self._analyze_languages(processed_texts),
                'readability_stats': self._analyze_readability(processed_texts),
                'content_stats': self._analyze_content_stats(processed_texts)
            }
            
            logger.info("Content batch analysis completed", 
                       content_count=len(processed_texts))
            
            return analysis
            
        except Exception as e:
            logger.error("Content batch analysis failed", error=str(e))
            raise ProcessingError(f"Content analysis failed: {str(e)}")
    
    def _analyze_sentiment_distribution(self, processed_texts: List[ProcessedText]) -> Dict:
        """Analyze sentiment distribution"""
        sentiments = [pt.sentiment['overall'] for pt in processed_texts]
        sentiment_counts = Counter(sentiments)
        
        total = len(sentiments)
        return {
            'positive': sentiment_counts.get('positive', 0) / total,
            'negative': sentiment_counts.get('negative', 0) / total,
            'neutral': sentiment_counts.get('neutral', 0) / total,
            'average_compound': np.mean([pt.sentiment['compound'] for pt in processed_texts])
        }
    
    def _get_top_keywords(self, processed_texts: List[ProcessedText], top_n: int = 20) -> List[Tuple[str, int]]:
        """Get top keywords across all texts"""
        all_keywords = []
        for pt in processed_texts:
            all_keywords.extend(pt.keywords)
        
        keyword_counts = Counter(all_keywords)
        return keyword_counts.most_common(top_n)
    
    def _analyze_entities(self, processed_texts: List[ProcessedText]) -> Dict:
        """Analyze named entities"""
        entity_counts = defaultdict(int)
        entity_types = defaultdict(int)
        
        for pt in processed_texts:
            for entity in pt.entities:
                entity_counts[entity['text']] += 1
                entity_types[entity['label']] += 1
        
        return {
            'top_entities': dict(Counter(entity_counts).most_common(10)),
            'entity_types': dict(entity_types)
        }
    
    def _analyze_languages(self, processed_texts: List[ProcessedText]) -> Dict:
        """Analyze language distribution"""
        languages = [pt.language for pt in processed_texts]
        language_counts = Counter(languages)
        
        total = len(languages)
        return {lang: count / total for lang, count in language_counts.items()}
    
    def _analyze_readability(self, processed_texts: List[ProcessedText]) -> Dict:
        """Analyze readability statistics"""
        scores = [pt.readability_score for pt in processed_texts]
        
        return {
            'average_readability': np.mean(scores),
            'median_readability': np.median(scores),
            'min_readability': np.min(scores),
            'max_readability': np.max(scores)
        }
    
    def _analyze_content_stats(self, processed_texts: List[ProcessedText]) -> Dict:
        """Analyze content statistics"""
        word_counts = [pt.text_stats['word_count'] for pt in processed_texts]
        char_counts = [pt.text_stats['char_count'] for pt in processed_texts]
        
        return {
            'average_word_count': np.mean(word_counts),
            'average_char_count': np.mean(char_counts),
            'median_word_count': np.median(word_counts),
            'total_words': sum(word_counts),
            'total_characters': sum(char_counts)
        }

# Global instances
text_processor = AdvancedTextProcessor()
topic_modeler = TopicModeler()
content_analyzer = ContentAnalyzer()
