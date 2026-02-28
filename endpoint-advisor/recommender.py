#!/usr/bin/env python3
"""
Recommender Module
Provides intelligent routing and endpoint recommendations
"""

from typing import Dict, List, Tuple
from collections import defaultdict
import re


class EndpointRecommender:
    """Recommends optimal tools and suggests new endpoints"""
    
    def __init__(self, tools: List[Dict], usage_stats: Dict = None, taxonomy: Dict = None):
        """
        Args:
            tools: List of tool definitions from registry
            usage_stats: Dictionary of usage statistics per tool
            taxonomy: Workflow taxonomy definitions
        """
        self.tools = tools
        self.usage_stats = usage_stats or {}
        self.taxonomy = taxonomy or {}
        
        # Build search indices
        self._build_indices()
    
    def _build_indices(self):
        """Build search indices for fast tool lookup"""
        self.tool_by_name = {}
        self.tools_by_keyword = defaultdict(list)
        
        for tool in self.tools:
            key = f"{tool['server_name']}.{tool['tool_name']}"
            self.tool_by_name[key] = tool
            
            # Index by keywords from name and description
            keywords = self._extract_keywords(tool['tool_name'])
            if tool.get('description'):
                keywords.update(self._extract_keywords(tool['description']))
            
            for keyword in keywords:
                self.tools_by_keyword[keyword].append(tool)
    
    def _extract_keywords(self, text: str) -> set:
        """Extract searchable keywords from text"""
        # Split on non-alphanumeric, lowercase, remove short words
        words = re.findall(r'\w+', text.lower())
        keywords = {w for w in words if len(w) > 2}
        return keywords
    
    def recommend_tool_for_task(
        self,
        task_description: str,
        top_k: int = 5
    ) -> List[Dict]:
        """
        Recommend the best existing tool(s) for a given task
        
        Args:
            task_description: Natural language description of the task
            top_k: Number of recommendations to return
            
        Returns:
            List of recommended tools with scores
        """
        # Extract keywords from task description
        task_keywords = self._extract_keywords(task_description)
        
        # Score each tool by relevance
        scored_tools = []
        
        for tool in self.tools:
            score = self._calculate_relevance_score(
                tool,
                task_keywords,
                task_description
            )
            
            if score > 0:
                # Get usage stats for this tool
                tool_key = f"{tool['server_name']}.{tool['tool_name']}"
                stats = self.usage_stats.get(tool_key, {})
                
                # Boost score by reliability
                success_rate = stats.get('success_rate', 0.5)
                avg_duration = stats.get('avg_duration_ms', 5000)
                
                # Performance factor (prefer fast, reliable tools)
                perf_factor = success_rate * (1 - min(avg_duration / 20000, 0.9))
                adjusted_score = score * (0.7 + 0.3 * perf_factor)
                
                scored_tools.append({
                    'server': tool['server_name'],
                    'tool': tool['tool_name'],
                    'description': tool.get('description', ''),
                    'relevance_score': adjusted_score,
                    'success_rate': success_rate,
                    'avg_duration_ms': avg_duration,
                    'usage_count': stats.get('total_calls', 0)
                })
        
        # Sort by adjusted score
        scored_tools.sort(key=lambda x: x['relevance_score'], reverse=True)
        
        return scored_tools[:top_k]
    
    def _calculate_relevance_score(
        self,
        tool: Dict,
        task_keywords: set,
        task_description: str
    ) -> float:
        """Calculate relevance score between a tool and task"""
        score = 0.0
        
        # Keyword matching in tool name (high weight)
        tool_name_keywords = self._extract_keywords(tool['tool_name'])
        name_matches = len(task_keywords & tool_name_keywords)
        score += name_matches * 3.0
        
        # Keyword matching in description (medium weight)
        if tool.get('description'):
            desc_keywords = self._extract_keywords(tool['description'])
            desc_matches = len(task_keywords & desc_keywords)
            score += desc_matches * 1.5
        
        # Category matching (if task mentions a workflow)
        if tool.get('category'):
            category_keywords = self._extract_keywords(tool['category'])
            cat_matches = len(task_keywords & category_keywords)
            score += cat_matches * 2.0
        
        # Exact phrase matching (bonus)
        task_lower = task_description.lower()
        tool_name_lower = tool['tool_name'].lower()
        
        # Check for operation + resource patterns
        operations = ['list', 'get', 'create', 'update', 'delete', 'refresh', 
                      'download', 'upload', 'publish', 'analyze', 'validate']
        
        for op in operations:
            if op in task_lower and op in tool_name_lower:
                score += 2.0
        
        return score
    
    def recommend_new_endpoints(
        self,
        gaps: List[Dict],
        limit: int = 10
    ) -> List[Dict]:
        """
        Recommend new endpoints to build based on gap analysis
        
        Args:
            gaps: List of gap findings from analyzer
            limit: Maximum recommendations
            
        Returns:
            List of endpoint recommendations with priority
        """
        recommendations = []
        
        for gap in gaps:
            workflow = gap.get('workflow', 'unknown')
            server = gap.get('server', 'unknown')
            missing_ops = gap.get('missing_operations', [])
            severity = gap.get('severity', 'medium')
            
            # Calculate priority score
            priority_score = self._calculate_priority_score(gap)
            
            for op in missing_ops:
                # Generate endpoint recommendation
                resource = gap.get('resource', 'resource')
                tool_name = f"{op}_{resource}"
                
                # Build description
                if gap.get('type') == 'incomplete_crud':
                    description = f"Complete CRUD operations for {resource} by adding {op} functionality"
                    rationale = f"CRUD pattern incomplete - {len(missing_ops)} operation(s) missing"
                else:
                    description = f"Add {op} operation for {workflow} workflow"
                    rationale = f"Gap identified in {workflow} - {severity} severity"
                
                recommendations.append({
                    'recommended_tool': tool_name,
                    'server': server,
                    'operation': op,
                    'workflow': workflow,
                    'description': description,
                    'rationale': rationale,
                    'priority_score': priority_score,
                    'priority': self._score_to_priority(priority_score),
                    'estimated_roi': self._estimate_new_endpoint_roi(gap, op)
                })
        
        # Sort by priority score
        recommendations.sort(key=lambda x: x['priority_score'], reverse=True)
        
        return recommendations[:limit]
    
    def _calculate_priority_score(self, gap: Dict) -> float:
        """Calculate priority score for a gap"""
        score = 50.0  # Base score
        
        severity = gap.get('severity', 'medium')
        if severity == 'high':
            score += 30.0
        elif severity == 'medium':
            score += 15.0
        
        # Boost for incomplete CRUD patterns (high value)
        if gap.get('type') == 'incomplete_crud':
            score += 20.0
        
        # Boost based on how many operations exist (more context = easier to build)
        existing_ops = gap.get('existing_operations', [])
        score += min(len(existing_ops) * 5, 20)
        
        return min(score, 100.0)
    
    def _score_to_priority(self, score: float) -> str:
        """Convert numeric score to priority label"""
        if score >= 80:
            return 'critical'
        elif score >= 60:
            return 'high'
        elif score >= 40:
            return 'medium'
        else:
            return 'low'
    
    def _estimate_new_endpoint_roi(self, gap: Dict, operation: str) -> float:
        """Estimate ROI for a proposed new endpoint"""
        # Base ROI estimate
        roi = 50.0
        
        # CRUD operations tend to be high value
        if operation in ['create', 'update', 'delete']:
            roi += 15.0
        elif operation in ['list', 'get']:
            roi += 10.0
        
        # High severity gaps have high ROI
        if gap.get('severity') == 'high':
            roi += 20.0
        
        # Check if similar tools exist and are heavily used
        server = gap.get('server')
        if server in self.usage_stats:
            server_stats = self.usage_stats[server]
            avg_usage = sum(s.get('total_calls', 0) for s in server_stats.values()) / max(len(server_stats), 1)
            if avg_usage > 50:
                roi += 15.0
        
        return min(roi, 100.0)
    
    def suggest_tool_consolidation(
        self,
        overlaps: List[Dict]
    ) -> List[Dict]:
        """
        Suggest which overlapping tools to consolidate
        
        Args:
            overlaps: List of overlap findings
            
        Returns:
            Consolidation recommendations
        """
        suggestions = []
        
        for overlap in overlaps:
            tools = overlap['tools']
            
            # Score each tool by usage and reliability
            tool_scores = []
            for tool_info in tools:
                tool_key = f"{tool_info['server']}.{tool_info['tool']}"
                stats = self.usage_stats.get(tool_key, {})
                
                usage = stats.get('total_calls', 0)
                success_rate = stats.get('success_rate', 0.0)
                
                score = usage * success_rate
                tool_scores.append({
                    'tool': tool_info,
                    'score': score,
                    'usage': usage,
                    'success_rate': success_rate
                })
            
            # Sort by score
            tool_scores.sort(key=lambda x: x['score'], reverse=True)
            
            # Recommend keeping the best one, deprecating others
            if len(tool_scores) > 1:
                keep = tool_scores[0]
                deprecate = tool_scores[1:]
                
                suggestions.append({
                    'signature': overlap['signature'],
                    'keep_tool': keep['tool'],
                    'deprecate_tools': [t['tool'] for t in deprecate],
                    'reason': f"Higher usage ({keep['usage']} calls) and reliability ({keep['success_rate']:.1%})"
                })
        
        return suggestions
    
    def generate_routing_guide(self, task_category: str = None) -> Dict:
        """
        Generate a routing guide for common tasks
        
        Args:
            task_category: Optional category to filter by
            
        Returns:
            Routing guide mapping tasks to recommended tools
        """
        guide = {
            'category': task_category or 'all',
            'routes': []
        }
        
        # Define common task patterns
        task_patterns = [
            "list all workbooks",
            "create new dashboard",
            "refresh data source",
            "download workbook",
            "validate data connections",
            "get incident metrics",
            "export jira issues",
            "analyze data quality"
        ]
        
        if task_category and task_category in self.taxonomy:
            # Add category-specific patterns
            category_config = self.taxonomy[task_category]
            operations = category_config.get('operations', [])
            resources = category_config.get('resources', [])
            
            for op in operations:
                for resource in resources:
                    task_patterns.append(f"{op} {resource}")
        
        # Get recommendations for each pattern
        for task in task_patterns:
            recommendations = self.recommend_tool_for_task(task, top_k=1)
            if recommendations:
                best = recommendations[0]
                guide['routes'].append({
                    'task': task,
                    'recommended_tool': f"{best['server']}.{best['tool']}",
                    'confidence': best['relevance_score']
                })
        
        return guide
