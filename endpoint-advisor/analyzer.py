#!/usr/bin/env python3
"""
Analyzer Module
Performs gap analysis, overlap detection, and endpoint scoring
"""

from typing import Dict, List, Set, Tuple
from collections import defaultdict
import re


class EndpointAnalyzer:
    """Analyzes MCP tool ecosystem for gaps, overlaps, and scoring"""
    
    def __init__(self, tools: List[Dict], usage_stats: Dict = None):
        """
        Args:
            tools: List of tool definitions from registry
            usage_stats: Dictionary of usage statistics per tool
        """
        self.tools = tools
        self.usage_stats = usage_stats or {}
        self.tools_by_server = self._group_by_server()
        self.tools_by_category = self._group_by_category()
    
    def _group_by_server(self) -> Dict[str, List[Dict]]:
        """Group tools by server name"""
        grouped = defaultdict(list)
        for tool in self.tools:
            grouped[tool['server_name']].append(tool)
        return dict(grouped)
    
    def _group_by_category(self) -> Dict[str, List[Dict]]:
        """Group tools by category"""
        grouped = defaultdict(list)
        for tool in self.tools:
            category = tool.get('category', 'uncategorized')
            grouped[category].append(tool)
        return dict(grouped)
    
    def analyze_gaps(self, taxonomy: Dict) -> List[Dict]:
        """
        Identify missing endpoints based on workflow taxonomy
        
        Args:
            taxonomy: Workflow categories and expected operations
            
        Returns:
            List of gap findings with recommendations
        """
        gaps = []
        
        for workflow, config in taxonomy.items():
            expected_ops = set(config.get('operations', []))
            target_server = config.get('server')
            
            # Get existing operations for this workflow
            existing_ops = set()
            for tool in self.tools:
                if tool.get('category') == workflow or tool['server_name'] == target_server:
                    # Extract operation type from tool name
                    op_type = self._extract_operation_type(tool['tool_name'])
                    if op_type:
                        existing_ops.add(op_type)
            
            # Find missing operations
            missing_ops = expected_ops - existing_ops
            
            if missing_ops:
                gaps.append({
                    'workflow': workflow,
                    'server': target_server,
                    'missing_operations': list(missing_ops),
                    'existing_operations': list(existing_ops),
                    'severity': 'high' if len(missing_ops) > len(existing_ops) else 'medium'
                })
        
        # Check for incomplete CRUD patterns
        crud_gaps = self._analyze_crud_completeness()
        gaps.extend(crud_gaps)
        
        return gaps
    
    def _extract_operation_type(self, tool_name: str) -> str:
        """Extract operation type from tool name (list, get, create, update, delete, etc.)"""
        tool_lower = tool_name.lower()
        
        # Common CRUD and operation patterns
        operations = {
            'list': ['list', 'get_all', 'fetch_all'],
            'get': ['get', 'fetch', 'retrieve', 'read'],
            'create': ['create', 'add', 'new', 'insert', 'publish'],
            'update': ['update', 'edit', 'modify', 'change'],
            'delete': ['delete', 'remove', 'destroy'],
            'refresh': ['refresh', 'reload', 'sync'],
            'download': ['download', 'export'],
            'upload': ['upload', 'import'],
            'analyze': ['analyze', 'check', 'validate', 'inspect'],
            'search': ['search', 'find', 'query']
        }
        
        for op_type, patterns in operations.items():
            for pattern in patterns:
                if pattern in tool_lower:
                    return op_type
        
        return None
    
    def _analyze_crud_completeness(self) -> List[Dict]:
        """Check if resource types have complete CRUD operations"""
        gaps = []
        
        # Extract resource types (e.g., "workbook", "datasource" from tool names)
        resource_ops = defaultdict(lambda: defaultdict(list))
        
        for tool in self.tools:
            op_type = self._extract_operation_type(tool['tool_name'])
            if op_type:
                # Extract resource type (noun in tool name)
                resource = self._extract_resource_type(tool['tool_name'])
                if resource:
                    resource_ops[tool['server_name']][resource].append(op_type)
        
        # Check completeness
        essential_ops = {'list', 'get', 'create'}
        
        for server, resources in resource_ops.items():
            for resource, ops in resources.items():
                ops_set = set(ops)
                missing = essential_ops - ops_set
                
                if missing and len(ops_set) >= 2:  # Only flag if some operations exist
                    gaps.append({
                        'workflow': f'CRUD_{resource}',
                        'server': server,
                        'resource': resource,
                        'missing_operations': list(missing),
                        'existing_operations': list(ops_set),
                        'severity': 'medium',
                        'type': 'incomplete_crud'
                    })
        
        return gaps
    
    def _extract_resource_type(self, tool_name: str) -> str:
        """Extract resource type from tool name"""
        # Common resource patterns
        resources = [
            'workbook', 'datasource', 'data_source', 'dashboard', 'view',
            'user', 'project', 'incident', 'ticket', 'issue', 'report',
            'metric', 'alert', 'job', 'connection', 'permission'
        ]
        
        tool_lower = tool_name.lower()
        for resource in resources:
            if resource in tool_lower:
                return resource.replace('_', '')
        
        return None
    
    def analyze_overlaps(self) -> List[Dict]:
        """
        Identify duplicate or overlapping functionality across MCPs
        
        Returns:
            List of overlap findings
        """
        overlaps = []
        
        # Group similar tools across servers
        tool_signatures = defaultdict(list)
        
        for tool in self.tools:
            # Create a signature based on operation type and resource
            op_type = self._extract_operation_type(tool['tool_name'])
            resource = self._extract_resource_type(tool['tool_name'])
            
            if op_type and resource:
                signature = f"{op_type}_{resource}"
                tool_signatures[signature].append({
                    'server': tool['server_name'],
                    'tool': tool['tool_name'],
                    'description': tool.get('description', '')
                })
        
        # Find duplicates
        for signature, tools in tool_signatures.items():
            if len(tools) > 1:
                overlaps.append({
                    'signature': signature,
                    'duplicate_count': len(tools),
                    'tools': tools,
                    'recommendation': 'Consider consolidating or clearly differentiating these tools'
                })
        
        return overlaps
    
    def score_endpoint_roi(
        self,
        server_name: str,
        tool_name: str,
        usage_stats: Dict = None,
        satisfaction: float = 3.0
    ) -> float:
        """
        Calculate ROI score for an endpoint
        
        Formula: ROI = (usage_frequency * success_rate * satisfaction) / (latency + error_rate + 1)
        
        Args:
            server_name: MCP server name
            tool_name: Tool name
            usage_stats: Usage statistics dict
            satisfaction: User satisfaction score (1-5)
            
        Returns:
            ROI score (0-100)
        """
        if usage_stats is None:
            tool_key = f"{server_name}.{tool_name}"
            usage_stats = self.usage_stats.get(tool_key, {})
        
        # Extract metrics with defaults
        usage_count = usage_stats.get('total_calls', 0)
        success_rate = usage_stats.get('success_rate', 0.0)
        avg_duration = usage_stats.get('avg_duration_ms', 1000)
        error_rate = usage_stats.get('error_rate', 0.0)
        
        # Normalize metrics
        usage_frequency = min(usage_count / 100, 1.0)  # Normalize to 0-1
        latency_penalty = min(avg_duration / 10000, 1.0)  # Normalize to 0-1
        satisfaction_norm = satisfaction / 5.0  # Normalize to 0-1
        
        # Calculate ROI
        numerator = usage_frequency * success_rate * satisfaction_norm
        denominator = latency_penalty + error_rate + 0.1  # Avoid division by zero
        
        roi = (numerator / denominator) * 100
        
        return min(roi, 100.0)
    
    def score_endpoint_reliability(
        self,
        server_name: str,
        tool_name: str,
        usage_stats: Dict = None
    ) -> float:
        """
        Calculate reliability score for an endpoint
        
        Formula: Reliability = (successful_calls / total_calls) * (1 - timeout_rate) * uptime
        
        Args:
            server_name: MCP server name
            tool_name: Tool name
            usage_stats: Usage statistics dict
            
        Returns:
            Reliability score (0-100)
        """
        if usage_stats is None:
            tool_key = f"{server_name}.{tool_name}"
            usage_stats = self.usage_stats.get(tool_key, {})
        
        # Extract metrics
        total_calls = usage_stats.get('total_calls', 0)
        successful_calls = usage_stats.get('successful_calls', 0)
        
        if total_calls == 0:
            return 0.0
        
        success_rate = successful_calls / total_calls
        
        # Estimate timeout rate (simplified - would need actual timeout tracking)
        error_rate = usage_stats.get('error_rate', 0.0)
        timeout_rate = error_rate * 0.3  # Assume 30% of errors are timeouts
        
        # Uptime (simplified - assume 100% if tool has recent usage)
        uptime = 1.0
        
        reliability = success_rate * (1 - timeout_rate) * uptime * 100
        
        return min(reliability, 100.0)
    
    def rank_endpoints_by_score(
        self,
        score_type: str = 'roi',
        limit: int = 20
    ) -> List[Dict]:
        """
        Rank all endpoints by specified score type
        
        Args:
            score_type: 'roi' or 'reliability'
            limit: Maximum number of results
            
        Returns:
            Sorted list of endpoints with scores
        """
        scored = []
        
        for tool in self.tools:
            if score_type == 'roi':
                score = self.score_endpoint_roi(
                    tool['server_name'],
                    tool['tool_name']
                )
            else:
                score = self.score_endpoint_reliability(
                    tool['server_name'],
                    tool['tool_name']
                )
            
            scored.append({
                'server': tool['server_name'],
                'tool': tool['tool_name'],
                'score': score,
                'score_type': score_type
            })
        
        # Sort by score descending
        scored.sort(key=lambda x: x['score'], reverse=True)
        
        return scored[:limit]
    
    def generate_summary_report(self) -> Dict:
        """Generate a comprehensive analysis summary"""
        return {
            'total_tools': len(self.tools),
            'servers': list(self.tools_by_server.keys()),
            'tools_per_server': {
                server: len(tools) 
                for server, tools in self.tools_by_server.items()
            },
            'categories': list(self.tools_by_category.keys()),
            'tools_per_category': {
                cat: len(tools)
                for cat, tools in self.tools_by_category.items()
            }
        }
