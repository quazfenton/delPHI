"""
delPHI Oracle - Advanced Graph Builder
Builds and analyzes social interaction graphs from various data sources
"""

import networkx as nx
import numpy as np
from typing import List, Dict, Optional, Tuple, Set, Any
from datetime import datetime, timedelta
from collections import defaultdict, Counter
import json
from dataclasses import dataclass, asdict

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.sqlite_manager import sqlite_manager
from ..ingestion.nitter_client import nitter_client

@dataclass
class GraphMetrics:
    """Container for graph analysis metrics"""
    node_count: int
    edge_count: int
    density: float
    average_clustering: float
    average_path_length: Optional[float]
    diameter: Optional[int]
    connected_components: int
    largest_component_size: int
    centrality_stats: Dict[str, Any]
    community_stats: Dict[str, Any]

@dataclass
class NodeMetrics:
    """Container for individual node metrics"""
    node_id: str
    degree: int
    in_degree: int
    out_degree: int
    betweenness_centrality: float
    closeness_centrality: float
    eigenvector_centrality: float
    pagerank: float
    clustering_coefficient: float
    community_id: Optional[int]

class AdvancedGraphBuilder:
    """Builds and analyzes complex social interaction graphs"""
    
    def __init__(self):
        self.graph = nx.DiGraph()
        self.node_attributes = {}
        self.edge_attributes = {}
        self.temporal_graphs = {}  # Store graphs by time period
        
    def clear_graph(self):
        """Clear the current graph"""
        self.graph.clear()
        self.node_attributes.clear()
        self.edge_attributes.clear()
        logger.info("Graph cleared")
    
    @monitor_performance("graph_build_from_posts")
    def build_from_posts(self, posts: List[Dict], include_content_similarity: bool = False) -> nx.DiGraph:
        """Build graph from post data"""
        try:
            self.clear_graph()
            
            # Track users and their interactions
            user_posts = defaultdict(list)
            post_interactions = defaultdict(list)
            
            # Process posts to extract interactions
            for post in posts:
                author = post.get('author', '')
                post_id = post.get('id', '')
                content = post.get('content', '')
                timestamp = post.get('timestamp', '')
                
                if not author or not post_id:
                    continue
                
                # Add user node
                self._add_user_node(author, post)
                
                # Store post for user
                user_posts[author].append({
                    'id': post_id,
                    'content': content,
                    'timestamp': timestamp,
                    'metrics': post.get('metrics', {})
                })
                
                # Extract mentions and replies from content
                mentions = self._extract_mentions(content)
                for mentioned_user in mentions:
                    if mentioned_user != author:
                        self._add_interaction_edge(author, mentioned_user, 'mention', post_id, timestamp)
                
                # Extract hashtags for topic connections
                hashtags = self._extract_hashtags(content)
                for hashtag in hashtags:
                    self._add_hashtag_connection(author, hashtag, post_id)
            
            # Add content similarity edges if requested
            if include_content_similarity:
                self._add_content_similarity_edges(user_posts)
            
            # Calculate and store graph metrics
            metrics = self.calculate_graph_metrics()
            
            logger.info("Graph built from posts", 
                       posts_count=len(posts),
                       nodes=self.graph.number_of_nodes(),
                       edges=self.graph.number_of_edges(),
                       density=metrics.density)
            
            return self.graph
            
        except Exception as e:
            logger.error("Graph building from posts failed", error=str(e))
            raise ProcessingError(f"Graph building failed: {str(e)}")
    
    @monitor_performance("graph_build_from_interactions")
    async def build_from_nitter_interactions(self, usernames: List[str], depth: int = 2) -> nx.DiGraph:
        """Build graph by crawling Nitter interactions"""
        try:
            self.clear_graph()
            
            visited_users = set()
            user_queue = [(username, 0) for username in usernames]
            
            while user_queue:
                current_user, current_depth = user_queue.pop(0)
                
                if current_user in visited_users or current_depth > depth:
                    continue
                
                visited_users.add(current_user)
                
                # Get user profile
                try:
                    profile = await nitter_client.get_user_profile(current_user)
                    if profile:
                        self._add_user_node(current_user, profile)
                except Exception as e:
                    logger.warning("Failed to get profile", username=current_user, error=str(e))
                    continue
                
                # Get user posts
                try:
                    posts = await nitter_client.get_user_posts(current_user, count=20)
                    
                    for post in posts:
                        post_id = post.get('id', '')
                        content = post.get('text', '')
                        timestamp = post.get('created_at', '')
                        
                        # Extract interactions from post
                        mentions = self._extract_mentions(content)
                        for mentioned_user in mentions:
                            if mentioned_user != current_user:
                                self._add_interaction_edge(current_user, mentioned_user, 'mention', post_id, timestamp)
                                
                                # Add to queue for next depth level
                                if current_depth < depth:
                                    user_queue.append((mentioned_user, current_depth + 1))
                        
                        # Add retweet relationships if available
                        if post.get('is_retweet') and post.get('retweeted_user'):
                            retweeted_user = post['retweeted_user']
                            self._add_interaction_edge(current_user, retweeted_user, 'retweet', post_id, timestamp)
                            
                            if current_depth < depth:
                                user_queue.append((retweeted_user, current_depth + 1))
                
                except Exception as e:
                    logger.warning("Failed to get posts", username=current_user, error=str(e))
                
                # Get followers/following relationships
                if current_depth < depth:
                    try:
                        followers_data = await nitter_client.get_user_followers(current_user)
                        followers = followers_data.get('followers', [])[:10]  # Limit to prevent explosion
                        
                        for follower in followers:
                            follower_username = follower.get('username', '')
                            if follower_username:
                                self._add_interaction_edge(follower_username, current_user, 'follow', '', '')
                                user_queue.append((follower_username, current_depth + 1))
                    
                    except Exception as e:
                        logger.warning("Failed to get followers", username=current_user, error=str(e))
            
            logger.info("Graph built from Nitter interactions", 
                       seed_users=len(usernames),
                       depth=depth,
                       visited_users=len(visited_users),
                       nodes=self.graph.number_of_nodes(),
                       edges=self.graph.number_of_edges())
            
            return self.graph
            
        except Exception as e:
            logger.error("Graph building from Nitter failed", error=str(e))
            raise ProcessingError(f"Nitter graph building failed: {str(e)}")
    
    def _add_user_node(self, username: str, user_data: Dict):
        """Add user node with attributes"""
        if not self.graph.has_node(username):
            attributes = {
                'type': 'user',
                'display_name': user_data.get('display_name', username),
                'followers_count': user_data.get('followers_count', 0),
                'following_count': user_data.get('following_count', 0),
                'posts_count': user_data.get('posts_count', 0),
                'verified': user_data.get('verified', False),
                'created_at': user_data.get('created_at', ''),
                'bio': user_data.get('bio', '')[:100],  # Truncate bio
                'added_at': datetime.utcnow().isoformat()
            }
            
            self.graph.add_node(username, **attributes)
            self.node_attributes[username] = attributes
    
    def _add_interaction_edge(self, source: str, target: str, interaction_type: str, 
                            post_id: str, timestamp: str):
        """Add interaction edge between users"""
        if source == target:
            return
        
        # Ensure both nodes exist
        if not self.graph.has_node(source):
            self._add_user_node(source, {'display_name': source})
        if not self.graph.has_node(target):
            self._add_user_node(target, {'display_name': target})
        
        # Create edge key for multigraph support
        edge_key = f"{interaction_type}_{post_id}_{timestamp}"
        
        if self.graph.has_edge(source, target):
            # Update existing edge
            edge_data = self.graph[source][target]
            interactions = edge_data.get('interactions', [])
            interactions.append({
                'type': interaction_type,
                'post_id': post_id,
                'timestamp': timestamp
            })
            edge_data['interactions'] = interactions
            edge_data['weight'] = len(interactions)
            edge_data['last_interaction'] = timestamp
        else:
            # Create new edge
            edge_data = {
                'interactions': [{
                    'type': interaction_type,
                    'post_id': post_id,
                    'timestamp': timestamp
                }],
                'weight': 1,
                'first_interaction': timestamp,
                'last_interaction': timestamp,
                'primary_type': interaction_type
            }
            self.graph.add_edge(source, target, **edge_data)
    
    def _add_hashtag_connection(self, user: str, hashtag: str, post_id: str):
        """Add connection between user and hashtag"""
        hashtag_node = f"#{hashtag}"
        
        if not self.graph.has_node(hashtag_node):
            self.graph.add_node(hashtag_node, type='hashtag', name=hashtag)
        
        if self.graph.has_edge(user, hashtag_node):
            edge_data = self.graph[user][hashtag_node]
            edge_data['weight'] += 1
            posts = edge_data.get('posts', [])
            posts.append(post_id)
            edge_data['posts'] = posts
        else:
            self.graph.add_edge(user, hashtag_node, 
                              type='hashtag_use', 
                              weight=1, 
                              posts=[post_id])
    
    def _extract_mentions(self, text: str) -> List[str]:
        """Extract @mentions from text"""
        import re
        mentions = re.findall(r'@(\w+)', text)
        return list(set(mentions))  # Remove duplicates
    
    def _extract_hashtags(self, text: str) -> List[str]:
        """Extract #hashtags from text"""
        import re
        hashtags = re.findall(r'#(\w+)', text)
        return list(set(hashtags))  # Remove duplicates
    
    def _add_content_similarity_edges(self, user_posts: Dict[str, List[Dict]]):
        """Add edges based on content similarity"""
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        
        try:
            # Prepare user content
            users = list(user_posts.keys())
            user_contents = []
            
            for user in users:
                posts = user_posts[user]
                combined_content = ' '.join([post['content'] for post in posts])
                user_contents.append(combined_content)
            
            if len(user_contents) < 2:
                return
            
            # Calculate TF-IDF similarity
            vectorizer = TfidfVectorizer(max_features=100, stop_words='english')
            tfidf_matrix = vectorizer.fit_transform(user_contents)
            similarity_matrix = cosine_similarity(tfidf_matrix)
            
            # Add similarity edges (threshold > 0.3)
            threshold = 0.3
            for i, user1 in enumerate(users):
                for j, user2 in enumerate(users):
                    if i < j and similarity_matrix[i][j] > threshold:
                        self.graph.add_edge(user1, user2, 
                                          type='content_similarity',
                                          similarity_score=similarity_matrix[i][j],
                                          weight=similarity_matrix[i][j])
            
            logger.debug("Content similarity edges added", 
                        threshold=threshold,
                        users_compared=len(users))
            
        except Exception as e:
            logger.warning("Failed to add content similarity edges", error=str(e))
    
    @monitor_performance("graph_metrics_calculation")
    def calculate_graph_metrics(self) -> GraphMetrics:
        """Calculate comprehensive graph metrics"""
        try:
            if self.graph.number_of_nodes() == 0:
                return GraphMetrics(0, 0, 0.0, 0.0, None, None, 0, 0, {}, {})
            
            # Basic metrics
            node_count = self.graph.number_of_nodes()
            edge_count = self.graph.number_of_edges()
            density = nx.density(self.graph)
            
            # Convert to undirected for some metrics
            undirected_graph = self.graph.to_undirected()
            
            # Clustering and path metrics
            try:
                average_clustering = nx.average_clustering(undirected_graph)
            except:
                average_clustering = 0.0
            
            # Path length and diameter (only for connected components)
            average_path_length = None
            diameter = None
            
            if nx.is_connected(undirected_graph):
                try:
                    average_path_length = nx.average_shortest_path_length(undirected_graph)
                    diameter = nx.diameter(undirected_graph)
                except:
                    pass
            
            # Connected components
            connected_components = nx.number_connected_components(undirected_graph)
            largest_cc = max(nx.connected_components(undirected_graph), key=len)
            largest_component_size = len(largest_cc)
            
            # Centrality measures (on largest component if disconnected)
            if largest_component_size > 1:
                largest_subgraph = undirected_graph.subgraph(largest_cc)
                
                betweenness = nx.betweenness_centrality(largest_subgraph, k=min(100, largest_component_size))
                closeness = nx.closeness_centrality(largest_subgraph)
                eigenvector = nx.eigenvector_centrality(largest_subgraph, max_iter=1000)
                pagerank = nx.pagerank(self.graph.subgraph(largest_cc), max_iter=1000)
                
                centrality_stats = {
                    'top_betweenness': sorted(betweenness.items(), key=lambda x: x[1], reverse=True)[:10],
                    'top_closeness': sorted(closeness.items(), key=lambda x: x[1], reverse=True)[:10],
                    'top_eigenvector': sorted(eigenvector.items(), key=lambda x: x[1], reverse=True)[:10],
                    'top_pagerank': sorted(pagerank.items(), key=lambda x: x[1], reverse=True)[:10],
                    'avg_betweenness': np.mean(list(betweenness.values())),
                    'avg_closeness': np.mean(list(closeness.values())),
                    'avg_eigenvector': np.mean(list(eigenvector.values())),
                    'avg_pagerank': np.mean(list(pagerank.values()))
                }
            else:
                centrality_stats = {}
            
            # Community detection
            community_stats = {}
            try:
                if largest_component_size > 2:
                    communities = nx.community.greedy_modularity_communities(largest_subgraph)
                    community_stats = {
                        'num_communities': len(communities),
                        'modularity': nx.community.modularity(largest_subgraph, communities),
                        'largest_community_size': max(len(c) for c in communities),
                        'avg_community_size': np.mean([len(c) for c in communities])
                    }
            except Exception as e:
                logger.warning("Community detection failed", error=str(e))
            
            metrics = GraphMetrics(
                node_count=node_count,
                edge_count=edge_count,
                density=density,
                average_clustering=average_clustering,
                average_path_length=average_path_length,
                diameter=diameter,
                connected_components=connected_components,
                largest_component_size=largest_component_size,
                centrality_stats=centrality_stats,
                community_stats=community_stats
            )
            
            logger.info("Graph metrics calculated", 
                       nodes=node_count,
                       edges=edge_count,
                       density=round(density, 4),
                       components=connected_components)
            
            return metrics
            
        except Exception as e:
            logger.error("Graph metrics calculation failed", error=str(e))
            raise ProcessingError(f"Graph metrics calculation failed: {str(e)}")
    
    def get_node_metrics(self, node_id: str) -> Optional[NodeMetrics]:
        """Get detailed metrics for a specific node"""
        if not self.graph.has_node(node_id):
            return None
        
        try:
            # Basic degree metrics
            degree = self.graph.degree(node_id)
            in_degree = self.graph.in_degree(node_id)
            out_degree = self.graph.out_degree(node_id)
            
            # Centrality metrics (calculate on demand)
            undirected_graph = self.graph.to_undirected()
            
            # Find connected component containing this node
            for component in nx.connected_components(undirected_graph):
                if node_id in component:
                    subgraph = undirected_graph.subgraph(component)
                    directed_subgraph = self.graph.subgraph(component)
                    
                    betweenness = nx.betweenness_centrality(subgraph, k=min(100, len(component)))
                    closeness = nx.closeness_centrality(subgraph)
                    eigenvector = nx.eigenvector_centrality(subgraph, max_iter=1000)
                    pagerank = nx.pagerank(directed_subgraph, max_iter=1000)
                    clustering = nx.clustering(subgraph)
                    
                    return NodeMetrics(
                        node_id=node_id,
                        degree=degree,
                        in_degree=in_degree,
                        out_degree=out_degree,
                        betweenness_centrality=betweenness.get(node_id, 0.0),
                        closeness_centrality=closeness.get(node_id, 0.0),
                        eigenvector_centrality=eigenvector.get(node_id, 0.0),
                        pagerank=pagerank.get(node_id, 0.0),
                        clustering_coefficient=clustering.get(node_id, 0.0),
                        community_id=None  # Would need community detection
                    )
            
            return None
            
        except Exception as e:
            logger.error("Node metrics calculation failed", node_id=node_id, error=str(e))
            return None
    
    def detect_influential_users(self, top_n: int = 10) -> List[Dict]:
        """Detect most influential users based on multiple metrics"""
        try:
            metrics = self.calculate_graph_metrics()
            centrality_stats = metrics.centrality_stats
            
            if not centrality_stats:
                return []
            
            # Combine different centrality measures
            user_scores = defaultdict(float)
            
            # Weight different centrality measures
            weights = {
                'pagerank': 0.4,
                'betweenness': 0.3,
                'eigenvector': 0.2,
                'closeness': 0.1
            }
            
            for measure, weight in weights.items():
                top_users = centrality_stats.get(f'top_{measure}', [])
                for user, score in top_users:
                    user_scores[user] += score * weight
            
            # Sort by combined score
            influential_users = sorted(user_scores.items(), key=lambda x: x[1], reverse=True)[:top_n]
            
            # Add node attributes
            result = []
            for user, score in influential_users:
                node_attrs = self.node_attributes.get(user, {})
                result.append({
                    'username': user,
                    'influence_score': score,
                    'followers_count': node_attrs.get('followers_count', 0),
                    'posts_count': node_attrs.get('posts_count', 0),
                    'verified': node_attrs.get('verified', False),
                    'display_name': node_attrs.get('display_name', user)
                })
            
            logger.info("Influential users detected", count=len(result))
            return result
            
        except Exception as e:
            logger.error("Influential user detection failed", error=str(e))
            return []
    
    def export_graph(self, format: str = 'json', include_attributes: bool = True) -> Dict:
        """Export graph in various formats"""
        try:
            if format == 'json':
                return self._export_json(include_attributes)
            elif format == 'gexf':
                return self._export_gexf()
            elif format == 'graphml':
                return self._export_graphml()
            else:
                raise ProcessingError(f"Unsupported export format: {format}")
                
        except Exception as e:
            logger.error("Graph export failed", format=format, error=str(e))
            raise ProcessingError(f"Graph export failed: {str(e)}")
    
    def _export_json(self, include_attributes: bool) -> Dict:
        """Export graph as JSON"""
        data = nx.node_link_data(self.graph)
        
        if include_attributes:
            # Add calculated metrics
            metrics = self.calculate_graph_metrics()
            data['graph_metrics'] = asdict(metrics)
        
        return data
    
    def _export_gexf(self) -> str:
        """Export graph as GEXF format"""
        import io
        buffer = io.StringIO()
        nx.write_gexf(self.graph, buffer)
        return buffer.getvalue()
    
    def _export_graphml(self) -> str:
        """Export graph as GraphML format"""
        import io
        buffer = io.StringIO()
        nx.write_graphml(self.graph, buffer)
        return buffer.getvalue()

# Global graph builder instance
graph_builder = AdvancedGraphBuilder()
