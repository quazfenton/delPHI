"""
delPHI Oracle - Anomaly Detection
Real-time anomaly and novelty detection for engagement and sentiment shifts
"""

from typing import List, Dict, Optional, Any
from datetime import datetime
import numpy as np
from sklearn.ensemble import IsolationForest

from ..core.logging import logger, monitor_performance


class AnomalyDetector:
    """Detects anomalies in engagement and sentiment patterns"""
    
    def __init__(self, contamination: float = 0.01):
        self.contamination = contamination
        self.model = IsolationForest(contamination=contamination, random_state=42)
    
    @monitor_performance("detect_engagement_anomalies")
    def detect_engagement_anomalies(self, engagement_data: List[Dict[str, Any]]) -> List[int]:
        """Detect anomalous engagement patterns"""
        if len(engagement_data) < 10:
            logger.warning("Insufficient data for anomaly detection", count=len(engagement_data))
            return []
        
        # Extract engagement metrics
        values = np.array([
            [
                item.get('likes', 0),
                item.get('retweets', 0),
                item.get('replies', 0)
            ]
            for item in engagement_data
        ])
        
        # Detect anomalies
        predictions = self.model.fit_predict(values)
        anomaly_indices = [i for i, pred in enumerate(predictions) if pred == -1]
        
        logger.info("Engagement anomalies detected", count=len(anomaly_indices))
        return anomaly_indices
    
    @monitor_performance("detect_sentiment_shift")
    def detect_sentiment_shift(self, sentiment_scores: List[float], 
                               window_size: int = 10) -> Optional[Dict[str, Any]]:
        """Detect significant sentiment shifts"""
        if len(sentiment_scores) < window_size * 2:
            return None
        
        # Calculate moving averages
        recent_avg = np.mean(sentiment_scores[-window_size:])
        baseline_avg = np.mean(sentiment_scores[:-window_size])
        
        # Calculate shift
        shift = recent_avg - baseline_avg
        shift_percent = (shift / abs(baseline_avg)) * 100 if baseline_avg != 0 else 0
        
        # Detect significant shift (>20% change)
        if abs(shift_percent) > 20:
            direction = "positive" if shift > 0 else "negative"
            logger.info("Sentiment shift detected", 
                       direction=direction,
                       shift_percent=shift_percent)
            
            return {
                'shift': shift,
                'shift_percent': shift_percent,
                'direction': direction,
                'baseline': baseline_avg,
                'recent': recent_avg
            }
        
        return None
    
    def detect_spike(self, values: List[float], threshold_std: float = 3.0) -> List[int]:
        """Detect spikes using standard deviation threshold"""
        if len(values) < 5:
            return []
        
        arr = np.array(values)
        mean = np.mean(arr)
        std = np.std(arr)
        
        spikes = [i for i, v in enumerate(values) if abs(v - mean) > threshold_std * std]
        
        if spikes:
            logger.info("Spikes detected", count=len(spikes))
        
        return spikes


# Export instance
anomaly_detector = AnomalyDetector()
