"""
delPHI Oracle - Trigger Engine
Rule-based automation and alert system
"""

import asyncio
from typing import List, Dict, Optional, Any, Callable
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum
import json
import re

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.sqlite_manager import sqlite_manager


class TriggerType(Enum):
    """Types of triggers"""
    PROFILE_CHANGE = "profile_change"
    FOLLOWER_THRESHOLD = "follower_threshold"
    ENGAGEMENT_SPIKE = "engagement_spike"
    KEYWORD_MATCH = "keyword_match"
    SCHEDULED = "scheduled"
    RSS_NEW_ITEM = "rss_new_item"
    CUSTOM = "custom"


class ActionType(Enum):
    """Types of actions"""
    LOG = "log"
    EMAIL = "email"
    WEBHOOK = "webhook"
    POST_THREAD = "post_thread"
    STORE_DATA = "store_data"
    CUSTOM = "custom"


@dataclass
class TriggerRule:
    """Represents a trigger rule"""
    rule_id: str
    name: str
    trigger_type: TriggerType
    conditions: Dict[str, Any]
    actions: List[Dict[str, Any]]
    enabled: bool
    created_at: datetime
    last_triggered: Optional[datetime]
    trigger_count: int


@dataclass
class TriggerEvent:
    """Represents a trigger event"""
    event_id: str
    rule_id: str
    trigger_type: TriggerType
    data: Dict[str, Any]
    triggered_at: datetime
    actions_executed: List[str]
    success: bool


class TriggerEngine:
    """Manages triggers and automated actions"""
    
    def __init__(self):
        self.rules_table = "trigger_rules"
        self.events_table = "trigger_events"
        self.action_handlers = {}
        self._ensure_tables()
        self._register_default_handlers()
    
    def _ensure_tables(self):
        """Create trigger tables"""
        
        # Rules table
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.rules_table} (
                rule_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                trigger_type TEXT NOT NULL,
                conditions TEXT NOT NULL,
                actions TEXT NOT NULL,
                enabled INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                last_triggered TEXT,
                trigger_count INTEGER DEFAULT 0
            )
        """)
        
        # Events table
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.events_table} (
                event_id TEXT PRIMARY KEY,
                rule_id TEXT NOT NULL,
                trigger_type TEXT NOT NULL,
                data TEXT,
                triggered_at TEXT NOT NULL,
                actions_executed TEXT,
                success INTEGER DEFAULT 1,
                FOREIGN KEY (rule_id) REFERENCES {self.rules_table}(rule_id)
            )
        """)
        
        # Create indexes
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_rule_type ON {self.rules_table}(trigger_type)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_event_rule ON {self.events_table}(rule_id)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_event_time ON {self.events_table}(triggered_at)"
        )
    
    def _register_default_handlers(self):
        """Register default action handlers"""
        self.register_action_handler('log', self._action_log)
        self.register_action_handler('webhook', self._action_webhook)
        self.register_action_handler('store_data', self._action_store_data)
    
    def register_action_handler(self, action_type: str, handler: Callable):
        """Register a custom action handler"""
        self.action_handlers[action_type] = handler
        logger.debug("Action handler registered", action_type=action_type)
    
    def create_rule(self, name: str, trigger_type: TriggerType,
                   conditions: Dict[str, Any],
                   actions: List[Dict[str, Any]]) -> TriggerRule:
        """Create a new trigger rule"""
        
        import hashlib
        rule_id = hashlib.sha256(f"{name}{datetime.utcnow().isoformat()}".encode()).hexdigest()[:16]
        
        created_at = datetime.utcnow()
        
        sqlite_manager.execute(f"""
            INSERT INTO {self.rules_table}
            (rule_id, name, trigger_type, conditions, actions, enabled, created_at, trigger_count)
            VALUES (?, ?, ?, ?, ?, 1, ?, 0)
        """, (
            rule_id,
            name,
            trigger_type.value,
            json.dumps(conditions),
            json.dumps(actions),
            created_at.isoformat()
        ))
        
        logger.info("Trigger rule created", 
                   rule_id=rule_id,
                   name=name,
                   trigger_type=trigger_type.value)
        
        rule = TriggerRule(
            rule_id=rule_id,
            name=name,
            trigger_type=trigger_type,
            conditions=conditions,
            actions=actions,
            enabled=True,
            created_at=created_at,
            last_triggered=None,
            trigger_count=0
        )
        
        return rule
    
    def get_rule(self, rule_id: str) -> Optional[TriggerRule]:
        """Get a trigger rule by ID"""
        
        row = sqlite_manager.fetch_one(
            f"SELECT * FROM {self.rules_table} WHERE rule_id = ?",
            (rule_id,)
        )
        
        if not row:
            return None
        
        return self._row_to_rule(row)
    
    def _row_to_rule(self, row: tuple) -> TriggerRule:
        """Convert database row to TriggerRule"""
        return TriggerRule(
            rule_id=row[0],
            name=row[1],
            trigger_type=TriggerType(row[2]),
            conditions=json.loads(row[3]),
            actions=json.loads(row[4]),
            enabled=bool(row[5]),
            created_at=datetime.fromisoformat(row[6]),
            last_triggered=datetime.fromisoformat(row[7]) if row[7] else None,
            trigger_count=row[8]
        )
    
    def get_rules(self, trigger_type: Optional[TriggerType] = None,
                 enabled_only: bool = True) -> List[TriggerRule]:
        """Get all trigger rules"""
        
        conditions = []
        params = []
        
        if trigger_type:
            conditions.append("trigger_type = ?")
            params.append(trigger_type.value)
        
        if enabled_only:
            conditions.append("enabled = 1")
        
        where_clause = " AND ".join(conditions) if conditions else "1=1"
        
        query = f"SELECT * FROM {self.rules_table} WHERE {where_clause}"
        rows = sqlite_manager.fetch_all(query, tuple(params))
        
        return [self._row_to_rule(row) for row in rows]
    
    def enable_rule(self, rule_id: str):
        """Enable a trigger rule"""
        sqlite_manager.execute(
            f"UPDATE {self.rules_table} SET enabled = 1 WHERE rule_id = ?",
            (rule_id,)
        )
        logger.info("Rule enabled", rule_id=rule_id)
    
    def disable_rule(self, rule_id: str):
        """Disable a trigger rule"""
        sqlite_manager.execute(
            f"UPDATE {self.rules_table} SET enabled = 0 WHERE rule_id = ?",
            (rule_id,)
        )
        logger.info("Rule disabled", rule_id=rule_id)
    
    def delete_rule(self, rule_id: str):
        """Delete a trigger rule"""
        sqlite_manager.execute(
            f"DELETE FROM {self.rules_table} WHERE rule_id = ?",
            (rule_id,)
        )
        logger.info("Rule deleted", rule_id=rule_id)
    
    def _check_condition(self, condition_type: str, condition_value: Any, 
                        actual_value: Any) -> bool:
        """Check if a condition is met"""
        
        if condition_type == 'equals':
            return actual_value == condition_value
        elif condition_type == 'not_equals':
            return actual_value != condition_value
        elif condition_type == 'greater_than':
            return actual_value > condition_value
        elif condition_type == 'less_than':
            return actual_value < condition_value
        elif condition_type == 'greater_or_equal':
            return actual_value >= condition_value
        elif condition_type == 'less_or_equal':
            return actual_value <= condition_value
        elif condition_type == 'contains':
            return condition_value in str(actual_value)
        elif condition_type == 'regex':
            return bool(re.search(condition_value, str(actual_value)))
        elif condition_type == 'in_list':
            return actual_value in condition_value
        else:
            logger.warning("Unknown condition type", condition_type=condition_type)
            return False
    
    def evaluate_conditions(self, rule: TriggerRule, data: Dict[str, Any]) -> bool:
        """Evaluate if rule conditions are met"""
        
        conditions = rule.conditions
        
        # Handle different trigger types
        if rule.trigger_type == TriggerType.PROFILE_CHANGE:
            # Check if specific fields changed
            required_changes = conditions.get('fields', [])
            actual_changes = data.get('changes', {})
            
            if required_changes:
                return any(field in actual_changes for field in required_changes)
            return len(actual_changes) > 0
        
        elif rule.trigger_type == TriggerType.FOLLOWER_THRESHOLD:
            # Check follower count threshold
            threshold = conditions.get('threshold', 0)
            operator = conditions.get('operator', 'greater_than')
            followers = data.get('followers_count', 0)
            
            return self._check_condition(operator, threshold, followers)
        
        elif rule.trigger_type == TriggerType.ENGAGEMENT_SPIKE:
            # Check engagement spike
            threshold_percent = conditions.get('threshold_percent', 50)
            current = data.get('current_engagement', 0)
            baseline = data.get('baseline_engagement', 0)
            
            if baseline == 0:
                return False
            
            percent_change = ((current - baseline) / baseline) * 100
            return percent_change >= threshold_percent
        
        elif rule.trigger_type == TriggerType.KEYWORD_MATCH:
            # Check keyword match
            keywords = conditions.get('keywords', [])
            content = data.get('content', '')
            match_type = conditions.get('match_type', 'any')  # 'any' or 'all'
            
            if match_type == 'any':
                return any(keyword.lower() in content.lower() for keyword in keywords)
            else:
                return all(keyword.lower() in content.lower() for keyword in keywords)
        
        elif rule.trigger_type == TriggerType.RSS_NEW_ITEM:
            # Check RSS item conditions
            if 'keywords' in conditions:
                keywords = conditions['keywords']
                title = data.get('title', '')
                content = data.get('content', '')
                combined = f"{title} {content}".lower()
                
                return any(keyword.lower() in combined for keyword in keywords)
            return True
        
        elif rule.trigger_type == TriggerType.CUSTOM:
            # Custom condition evaluation
            for key, condition in conditions.items():
                if key not in data:
                    return False
                
                operator = condition.get('operator', 'equals')
                value = condition.get('value')
                
                if not self._check_condition(operator, value, data[key]):
                    return False
            
            return True
        
        return True
    
    async def _action_log(self, action: Dict[str, Any], data: Dict[str, Any]) -> bool:
        """Log action handler"""
        message = action.get('message', 'Trigger fired')
        level = action.get('level', 'info')
        
        log_data = {
            'message': message,
            'trigger_data': data
        }
        
        if level == 'info':
            logger.info("Trigger action: log", **log_data)
        elif level == 'warning':
            logger.warning("Trigger action: log", **log_data)
        elif level == 'error':
            logger.error("Trigger action: log", **log_data)
        
        return True
    
    async def _action_webhook(self, action: Dict[str, Any], data: Dict[str, Any]) -> bool:
        """Webhook action handler"""
        import httpx
        
        url = action.get('url')
        if not url:
            logger.error("Webhook action missing URL")
            return False
        
        method = action.get('method', 'POST').upper()
        headers = action.get('headers', {})
        
        payload = {
            'trigger_data': data,
            'timestamp': datetime.utcnow().isoformat()
        }
        
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                if method == 'POST':
                    response = await client.post(url, json=payload, headers=headers)
                elif method == 'GET':
                    response = await client.get(url, params=payload, headers=headers)
                else:
                    logger.error("Unsupported webhook method", method=method)
                    return False
                
                if response.status_code < 400:
                    logger.info("Webhook action successful", 
                              url=url, 
                              status_code=response.status_code)
                    return True
                else:
                    logger.warning("Webhook action failed", 
                                 url=url, 
                                 status_code=response.status_code)
                    return False
                    
        except Exception as e:
            logger.error("Webhook action error", url=url, error=str(e))
            return False
    
    async def _action_store_data(self, action: Dict[str, Any], data: Dict[str, Any]) -> bool:
        """Store data action handler"""
        storage_key = action.get('key', 'trigger_data')
        
        # Store in a simple key-value table
        sqlite_manager.execute("""
            CREATE TABLE IF NOT EXISTS trigger_storage (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT
            )
        """)
        
        sqlite_manager.execute("""
            INSERT OR REPLACE INTO trigger_storage (key, value, updated_at)
            VALUES (?, ?, ?)
        """, (storage_key, json.dumps(data), datetime.utcnow().isoformat()))
        
        logger.info("Data stored", key=storage_key)
        return True
    
    @monitor_performance("execute_actions")
    async def execute_actions(self, rule: TriggerRule, data: Dict[str, Any]) -> List[str]:
        """Execute all actions for a triggered rule"""
        
        executed_actions = []
        
        for action in rule.actions:
            action_type = action.get('type')
            
            if action_type not in self.action_handlers:
                logger.warning("Unknown action type", action_type=action_type)
                continue
            
            try:
                handler = self.action_handlers[action_type]
                success = await handler(action, data)
                
                if success:
                    executed_actions.append(action_type)
                    logger.debug("Action executed", 
                               action_type=action_type,
                               rule_id=rule.rule_id)
                else:
                    logger.warning("Action failed", 
                                 action_type=action_type,
                                 rule_id=rule.rule_id)
                    
            except Exception as e:
                logger.error("Action execution error", 
                           action_type=action_type,
                           error=str(e))
        
        return executed_actions
    
    @monitor_performance("check_and_trigger")
    async def check_and_trigger(self, trigger_type: TriggerType, 
                               data: Dict[str, Any]) -> List[TriggerEvent]:
        """Check rules and trigger actions"""
        
        # Get relevant rules
        rules = self.get_rules(trigger_type=trigger_type, enabled_only=True)
        
        if not rules:
            logger.debug("No rules found for trigger type", trigger_type=trigger_type.value)
            return []
        
        triggered_events = []
        
        for rule in rules:
            try:
                # Evaluate conditions
                if not self.evaluate_conditions(rule, data):
                    logger.debug("Rule conditions not met", rule_id=rule.rule_id)
                    continue
                
                # Execute actions
                executed_actions = await self.execute_actions(rule, data)
                
                # Create event
                import hashlib
                event_id = hashlib.sha256(
                    f"{rule.rule_id}{datetime.utcnow().isoformat()}".encode()
                ).hexdigest()[:16]
                
                triggered_at = datetime.utcnow()
                
                # Store event
                sqlite_manager.execute(f"""
                    INSERT INTO {self.events_table}
                    (event_id, rule_id, trigger_type, data, triggered_at, actions_executed, success)
                    VALUES (?, ?, ?, ?, ?, ?, 1)
                """, (
                    event_id,
                    rule.rule_id,
                    trigger_type.value,
                    json.dumps(data),
                    triggered_at.isoformat(),
                    json.dumps(executed_actions)
                ))
                
                # Update rule
                sqlite_manager.execute(f"""
                    UPDATE {self.rules_table}
                    SET last_triggered = ?, trigger_count = trigger_count + 1
                    WHERE rule_id = ?
                """, (triggered_at.isoformat(), rule.rule_id))
                
                event = TriggerEvent(
                    event_id=event_id,
                    rule_id=rule.rule_id,
                    trigger_type=trigger_type,
                    data=data,
                    triggered_at=triggered_at,
                    actions_executed=executed_actions,
                    success=True
                )
                
                triggered_events.append(event)
                
                logger.info("Rule triggered", 
                          rule_id=rule.rule_id,
                          rule_name=rule.name,
                          actions_executed=len(executed_actions))
                
            except Exception as e:
                logger.error("Rule trigger failed", 
                           rule_id=rule.rule_id,
                           error=str(e))
        
        return triggered_events
    
    def get_recent_events(self, rule_id: Optional[str] = None,
                         limit: int = 50) -> List[TriggerEvent]:
        """Get recent trigger events"""
        
        if rule_id:
            query = f"""
                SELECT * FROM {self.events_table}
                WHERE rule_id = ?
                ORDER BY triggered_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (rule_id, limit))
        else:
            query = f"""
                SELECT * FROM {self.events_table}
                ORDER BY triggered_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (limit,))
        
        events = []
        for row in rows:
            event = TriggerEvent(
                event_id=row[0],
                rule_id=row[1],
                trigger_type=TriggerType(row[2]),
                data=json.loads(row[3]) if row[3] else {},
                triggered_at=datetime.fromisoformat(row[4]),
                actions_executed=json.loads(row[5]) if row[5] else [],
                success=bool(row[6])
            )
            events.append(event)
        
        return events
    
    def get_trigger_stats(self) -> Dict[str, Any]:
        """Get statistics about triggers"""
        
        total_rules = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.rules_table}"
        )[0]
        
        enabled_rules = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.rules_table} WHERE enabled = 1"
        )[0]
        
        total_events = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.events_table}"
        )[0]
        
        events_today = sqlite_manager.fetch_one(
            f"""SELECT COUNT(*) FROM {self.events_table}
               WHERE triggered_at > ?""",
            ((datetime.utcnow() - timedelta(days=1)).isoformat(),)
        )[0]
        
        by_type = sqlite_manager.fetch_all(
            f"""SELECT trigger_type, COUNT(*) as count
               FROM {self.rules_table}
               GROUP BY trigger_type"""
        )
        
        return {
            'total_rules': total_rules,
            'enabled_rules': enabled_rules,
            'total_events': total_events,
            'events_today': events_today,
            'rules_by_type': {row[0]: row[1] for row in by_type}
        }


# Utility functions for common trigger patterns
def create_follower_alert(username: str, threshold: int, 
                         webhook_url: Optional[str] = None) -> TriggerRule:
    """Create a follower threshold alert"""
    engine = TriggerEngine()
    
    actions = [
        {'type': 'log', 'message': f'{username} reached {threshold} followers!', 'level': 'info'}
    ]
    
    if webhook_url:
        actions.append({'type': 'webhook', 'url': webhook_url, 'method': 'POST'})
    
    return engine.create_rule(
        name=f"Follower Alert: {username} @ {threshold}",
        trigger_type=TriggerType.FOLLOWER_THRESHOLD,
        conditions={'threshold': threshold, 'operator': 'greater_or_equal'},
        actions=actions
    )


def create_keyword_monitor(keywords: List[str], 
                          webhook_url: Optional[str] = None) -> TriggerRule:
    """Create a keyword monitoring rule"""
    engine = TriggerEngine()
    
    actions = [
        {'type': 'log', 'message': f'Keywords detected: {keywords}', 'level': 'info'}
    ]
    
    if webhook_url:
        actions.append({'type': 'webhook', 'url': webhook_url, 'method': 'POST'})
    
    return engine.create_rule(
        name=f"Keyword Monitor: {', '.join(keywords[:3])}...",
        trigger_type=TriggerType.KEYWORD_MATCH,
        conditions={'keywords': keywords, 'match_type': 'any'},
        actions=actions
    )


# Export instance
trigger_engine = TriggerEngine()
