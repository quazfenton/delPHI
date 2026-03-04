"""
delPHI Oracle - LLM Provider Abstraction
Support for multiple LLM providers: OpenAI, Anthropic, Ollama, llama.cpp, Google Gemini
"""

import asyncio
from abc import ABC, abstractmethod
from enum import Enum
from typing import Optional, Dict, Any, List, AsyncIterator
from dataclasses import dataclass
from datetime import datetime
import httpx
import json

from ..core.config import config, get_api_key
from ..core.logging import logger, monitor_performance, ProcessingError


class LLMProvider(Enum):
    """Supported LLM providers"""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OLLAMA = "ollama"
    LLAMA_CPP = "llama_cpp"
    GEMINI = "gemini"
    LOCAL = "local"  # Generic local endpoint


class ModelCapability(Enum):
    """Model capabilities for routing"""
    CHAT = "chat"
    COMPLETION = "completion"
    EMBEDDING = "embedding"
    VISION = "vision"
    FUNCTION_CALLING = "function_calling"


@dataclass
class LLMResponse:
    """Standardized LLM response"""
    content: str
    model: str
    provider: LLMProvider
    tokens_used: int
    finish_reason: str
    raw_response: Optional[Dict] = None
    cost_usd: float = 0.0


@dataclass
class LLMRequest:
    """Standardized LLM request"""
    prompt: str
    system_prompt: Optional[str] = None
    max_tokens: int = 1000
    temperature: float = 0.7
    top_p: float = 1.0
    frequency_penalty: float = 0.0
    presence_penalty: float = 0.0
    stop_sequences: Optional[List[str]] = None
    stream: bool = False


class LLMProviderBase(ABC):
    """Abstract base class for LLM providers"""
    
    def __init__(self, provider: LLMProvider, default_model: str):
        self.provider = provider
        self.default_model = default_model
        self._capabilities: List[ModelCapability] = [ModelCapability.CHAT]
    
    @property
    @abstractmethod
    def pricing(self) -> Dict[str, float]:
        """Return pricing per 1K tokens: {'input': 0.001, 'output': 0.002}"""
        pass
    
    @abstractmethod
    async def generate(self, request: LLMRequest, model: Optional[str] = None) -> LLMResponse:
        """Generate text completion"""
        pass
    
    @abstractmethod
    async def generate_stream(self, request: LLMRequest, model: Optional[str] = None) -> AsyncIterator[str]:
        """Stream text completion"""
        pass
    
    def estimate_cost(self, tokens: int, is_input: bool = True) -> float:
        """Estimate cost for token count"""
        rate = self.pricing['input'] if is_input else self.pricing['output']
        return (tokens * rate) / 1000
    
    def get_capabilities(self) -> List[ModelCapability]:
        """Get provider capabilities"""
        return self._capabilities
    
    async def health_check(self) -> bool:
        """Check if provider is healthy"""
        try:
            request = LLMRequest(
                prompt="Hello",
                max_tokens=5,
                temperature=0
            )
            response = await self.generate(request)
            return bool(response.content)
        except:
            return False


class OpenAIProvider(LLMProviderBase):
    """OpenAI API provider (GPT-3.5, GPT-4, GPT-4o)"""
    
    def __init__(self, api_key: Optional[str] = None, 
                 default_model: str = "gpt-4o-mini"):
        super().__init__(LLMProvider.OPENAI, default_model)
        self.api_key = api_key or get_api_key("openai")
        self.base_url = "https://api.openai.com/v1"
        self._capabilities.append(ModelCapability.FUNCTION_CALLING)
        self._capabilities.append(ModelCapability.VISION)
        
        if not self.api_key:
            logger.warning("OpenAI API key not configured")
    
    @property
    def pricing(self) -> Dict[str, float]:
        """OpenAI pricing per 1K tokens (as of 2024)"""
        return {
            "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
            "gpt-4o": {"input": 0.005, "output": 0.015},
            "gpt-4-turbo": {"input": 0.01, "output": 0.03},
            "gpt-4": {"input": 0.03, "output": 0.06},
            "gpt-3.5-turbo": {"input": 0.0005, "output": 0.0015}
        }.get(self.default_model, {"input": 0.001, "output": 0.002})
    
    @monitor_performance("openai_generate")
    async def generate(self, request: LLMRequest, model: Optional[str] = None) -> LLMResponse:
        """Generate using OpenAI API"""
        if not self.api_key:
            raise ProcessingError("OpenAI API key not configured")
        
        model = model or self.default_model
        pricing = self.pricing.get(model, self.pricing)
        
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": model,
                        "messages": messages,
                        "max_tokens": request.max_tokens,
                        "temperature": request.temperature,
                        "top_p": request.top_p,
                        "frequency_penalty": request.frequency_penalty,
                        "presence_penalty": request.presence_penalty,
                        "stop": request.stop_sequences,
                        "stream": request.stream
                    }
                )
                
                if response.status_code != 200:
                    error_data = response.json()
                    raise ProcessingError(f"OpenAI API error: {error_data.get('error', {}).get('message', 'Unknown error')}")
                
                data = response.json()
                content = data['choices'][0]['message']['content']
                usage = data.get('usage', {})
                
                # Calculate cost
                input_tokens = usage.get('prompt_tokens', 0)
                output_tokens = usage.get('completion_tokens', 0)
                cost = (input_tokens * pricing['input'] + output_tokens * pricing['output']) / 1000
                
                return LLMResponse(
                    content=content,
                    model=model,
                    provider=LLMProvider.OPENAI,
                    tokens_used=input_tokens + output_tokens,
                    finish_reason=data['choices'][0]['finish_reason'],
                    raw_response=data,
                    cost_usd=cost
                )
                
        except httpx.TimeoutException:
            raise ProcessingError("OpenAI API timeout")
        except Exception as e:
            raise ProcessingError(f"OpenAI generation failed: {str(e)}")
    
    async def generate_stream(self, request: LLMRequest, model: Optional[str] = None) -> AsyncIterator[str]:
        """Stream generation using OpenAI API"""
        request.stream = True
        
        if not self.api_key:
            raise ProcessingError("OpenAI API key not configured")
        
        model = model or self.default_model
        
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        
        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": request.max_tokens,
                    "temperature": request.temperature,
                    "stream": True
                }
            ) as response:
                response.raise_for_status()
                
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        data = line[6:]
                        if data == "[DONE]":
                            break
                        
                        try:
                            chunk = json.loads(data)
                            delta = chunk['choices'][0]['delta']
                            if 'content' in delta:
                                yield delta['content']
                        except json.JSONDecodeError:
                            continue


class OllamaProvider(LLMProviderBase):
    """
    Ollama provider for local LLM execution.
    Supports llama3.1, mistral, mixtral, and 100+ models available via Ollama.
    """
    
    def __init__(self, base_url: str = "http://localhost:11434",
                 default_model: str = "llama3.1"):
        super().__init__(LLMProvider.OLLAMA, default_model)
        self.base_url = base_url.rstrip('/')
        self._capabilities.append(ModelCapability.COMPLETION)
        
        logger.info("Ollama provider initialized", model=default_model, url=base_url)
    
    @property
    def pricing(self) -> Dict[str, float]:
        """Ollama is free (local execution)"""
        return {"input": 0.0, "output": 0.0}
    
    @monitor_performance("ollama_generate")
    async def generate(self, request: LLMRequest, model: Optional[str] = None) -> LLMResponse:
        """Generate using Ollama API"""
        model = model or self.default_model
        
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                # Ollama generate endpoint
                response = await client.post(
                    f"{self.base_url}/api/generate",
                    json={
                        "model": model,
                        "prompt": request.prompt,
                        "system": request.system_prompt or "",
                        "stream": False,
                        "options": {
                            "num_predict": request.max_tokens,
                            "temperature": request.temperature,
                            "top_p": request.top_p,
                            "frequency_penalty": request.frequency_penalty,
                            "presence_penalty": request.presence_penalty,
                            "stop": request.stop_sequences or []
                        }
                    }
                )
                
                if response.status_code != 200:
                    error_text = response.text
                    raise ProcessingError(f"Ollama API error: {error_text}")
                
                data = response.json()
                content = data.get('response', '')
                
                return LLMResponse(
                    content=content,
                    model=model,
                    provider=LLMProvider.OLLAMA,
                    tokens_used=data.get('eval_count', 0) + data.get('prompt_eval_count', 0),
                    finish_reason='stop' if not data.get('done', True) else 'length',
                    raw_response=data,
                    cost_usd=0.0
                )
                
        except httpx.ConnectError:
            raise ProcessingError(
                "Cannot connect to Ollama. Ensure Ollama is running at "
                f"{self.base_url}. Run 'ollama serve' to start it."
            )
        except httpx.TimeoutException:
            raise ProcessingError("Ollama generation timeout - model may be loading")
        except Exception as e:
            raise ProcessingError(f"Ollama generation failed: {str(e)}")
    
    async def generate_stream(self, request: LLMRequest, model: Optional[str] = None) -> AsyncIterator[str]:
        """Stream generation using Ollama"""
        model = model or self.default_model
        
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/generate",
                json={
                    "model": model,
                    "prompt": request.prompt,
                    "system": request.system_prompt or "",
                    "stream": True,
                    "options": {
                        "num_predict": request.max_tokens,
                        "temperature": request.temperature
                    }
                }
            ) as response:
                response.raise_for_status()
                
                async for line in response.aiter_lines():
                    if line:
                        try:
                            chunk = json.loads(line)
                            if 'response' in chunk:
                                yield chunk['response']
                            if chunk.get('done', False):
                                break
                        except json.JSONDecodeError:
                            continue
    
    async def list_models(self) -> List[str]:
        """List available Ollama models"""
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                if response.status_code == 200:
                    data = response.json()
                    return [model['name'] for model in data.get('models', [])]
        except:
            pass
        return []
    
    async def pull_model(self, model_name: str) -> bool:
        """Pull a model from Ollama library"""
        try:
            async with httpx.AsyncClient(timeout=300.0) as client:
                response = await client.post(
                    f"{self.base_url}/api/pull",
                    json={"name": model_name, "stream": False}
                )
                return response.status_code == 200
        except:
            return False


class AnthropicProvider(LLMProviderBase):
    """Anthropic Claude provider"""
    
    def __init__(self, api_key: Optional[str] = None,
                 default_model: str = "claude-3-sonnet-20240229"):
        super().__init__(LLMProvider.ANTHROPIC, default_model)
        self.api_key = api_key or get_api_key("anthropic")
        self.base_url = "https://api.anthropic.com/v1"
        self._capabilities.append(ModelCapability.VISION)
        
        if not self.api_key:
            logger.warning("Anthropic API key not configured")
    
    @property
    def pricing(self) -> Dict[str, float]:
        """Anthropic pricing per 1K tokens"""
        return {
            "claude-3-opus-20240229": {"input": 0.015, "output": 0.075},
            "claude-3-sonnet-20240229": {"input": 0.003, "output": 0.015},
            "claude-3-haiku-20240307": {"input": 0.00025, "output": 0.00125}
        }.get(self.default_model, {"input": 0.003, "output": 0.015})
    
    @monitor_performance("anthropic_generate")
    async def generate(self, request: LLMRequest, model: Optional[str] = None) -> LLMResponse:
        """Generate using Anthropic API"""
        if not self.api_key:
            raise ProcessingError("Anthropic API key not configured")
        
        model = model or self.default_model
        pricing = self.pricing.get(model, self.pricing)
        
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    f"{self.base_url}/messages",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json"
                    },
                    json={
                        "model": model,
                        "max_tokens": request.max_tokens,
                        "messages": [{"role": "user", "content": request.prompt}],
                        "system": request.system_prompt or "",
                        "temperature": request.temperature,
                        "top_p": request.top_p
                    }
                )
                
                if response.status_code != 200:
                    error_data = response.json()
                    raise ProcessingError(f"Anthropic API error: {error_data}")
                
                data = response.json()
                content = data['content'][0]['text']
                usage = data.get('usage', {})
                
                input_tokens = usage.get('input_tokens', 0)
                output_tokens = usage.get('output_tokens', 0)
                cost = (input_tokens * pricing['input'] + output_tokens * pricing['output']) / 1000
                
                return LLMResponse(
                    content=content,
                    model=model,
                    provider=LLMProvider.ANTHROPIC,
                    tokens_used=input_tokens + output_tokens,
                    finish_reason=data.get('stop_reason', 'stop'),
                    raw_response=data,
                    cost_usd=cost
                )
                
        except Exception as e:
            raise ProcessingError(f"Anthropic generation failed: {str(e)}")
    
    async def generate_stream(self, request: LLMRequest, model: Optional[str] = None) -> AsyncIterator[str]:
        """Streaming not yet implemented for Anthropic"""
        raise NotImplementedError("Streaming not yet supported for Anthropic")


class GeminiProvider(LLMProviderBase):
    """Google Gemini provider"""
    
    def __init__(self, api_key: Optional[str] = None,
                 default_model: str = "gemini-pro"):
        super().__init__(LLMProvider.GEMINI, default_model)
        self.api_key = api_key or get_api_key("gemini")
        self.base_url = "https://generativelanguage.googleapis.com/v1beta"
        
        if not self.api_key:
            logger.warning("Gemini API key not configured")
    
    @property
    def pricing(self) -> Dict[str, float]:
        """Gemini pricing (free tier available)"""
        return {"input": 0.00025, "output": 0.0005}
    
    @monitor_performance("gemini_generate")
    async def generate(self, request: LLMRequest, model: Optional[str] = None) -> LLMResponse:
        """Generate using Gemini API"""
        if not self.api_key:
            raise ProcessingError("Gemini API key not configured")
        
        model = model or self.default_model
        
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    f"{self.base_url}/models/{model}:generateContent",
                    params={"key": self.api_key},
                    json={
                        "contents": [{"parts": [{"text": request.prompt}]}],
                        "generationConfig": {
                            "maxOutputTokens": request.max_tokens,
                            "temperature": request.temperature,
                            "topP": request.top_p
                        }
                    }
                )
                
                if response.status_code != 200:
                    error_data = response.json()
                    raise ProcessingError(f"Gemini API error: {error_data}")
                
                data = response.json()
                content = data['candidates'][0]['content']['parts'][0]['text']
                
                return LLMResponse(
                    content=content,
                    model=model,
                    provider=LLMProvider.GEMINI,
                    tokens_used=0,  # Gemini doesn't provide token counts
                    finish_reason=data['candidates'][0]['finishReason'],
                    raw_response=data,
                    cost_usd=0.0  # Free tier
                )
                
        except Exception as e:
            raise ProcessingError(f"Gemini generation failed: {str(e)}")
    
    async def generate_stream(self, request: LLMRequest, model: Optional[str] = None) -> AsyncIterator[str]:
        """Streaming not yet implemented for Gemini"""
        raise NotImplementedError("Streaming not yet supported for Gemini")


class LLMProviderRouter:
    """
    Routes LLM requests to appropriate provider based on:
    - Availability
    - Cost
    - Capabilities needed
    - User preference
    """
    
    def __init__(self, default_provider: LLMProvider = LLMProvider.OPENAI):
        self.providers: Dict[LLMProvider, LLMProviderBase] = {}
        self.default_provider = default_provider
        self._initialize_providers()
    
    def _initialize_providers(self):
        """Initialize all configured providers"""
        # OpenAI
        if get_api_key("openai"):
            self.providers[LLMProvider.OPENAI] = OpenAIProvider()
            logger.info("OpenAI provider initialized")
        
        # Ollama (always available if running)
        try:
            ollama = OllamaProvider()
            self.providers[LLMProvider.OLLAMA] = ollama
            logger.info("Ollama provider initialized")
        except Exception as e:
            logger.debug("Ollama not available", error=str(e))
        
        # Anthropic
        if get_api_key("anthropic"):
            self.providers[LLMProvider.ANTHROPIC] = AnthropicProvider()
            logger.info("Anthropic provider initialized")
        
        # Gemini
        if get_api_key("gemini"):
            self.providers[LLMProvider.GEMINI] = GeminiProvider()
            logger.info("Gemini provider initialized")
        
        if not self.providers:
            logger.warning("No LLM providers configured - only rule-based rewording will work")
    
    def get_provider(self, provider: Optional[LLMProvider] = None) -> LLMProviderBase:
        """Get provider instance"""
        if provider is None:
            provider = self.default_provider
        
        if provider not in self.providers:
            # Fallback to first available provider
            if self.providers:
                fallback = list(self.providers.keys())[0]
                logger.warning(f"Provider {provider} not available, using {fallback}")
                return self.providers[fallback]
            raise ProcessingError("No LLM providers configured")
        
        return self.providers[provider]
    
    async def generate(self, request: LLMRequest, 
                      provider: Optional[LLMProvider] = None,
                      model: Optional[str] = None,
                      fallback: bool = True) -> LLMResponse:
        """Generate with automatic fallback"""
        
        provider_to_use = provider or self.default_provider
        
        try:
            provider_instance = self.get_provider(provider_to_use)
            return await provider_instance.generate(request, model)
        except Exception as e:
            if not fallback:
                raise
            
            logger.warning("Primary provider failed, trying fallbacks",
                          provider=provider_to_use, error=str(e))
            
            # Try other providers
            for fallback_provider in self.providers.values():
                if fallback_provider.provider != provider_to_use:
                    try:
                        logger.info("Using fallback provider", provider=fallback_provider.provider.value)
                        return await fallback_provider.generate(request, model)
                    except Exception as fallback_error:
                        logger.warning("Fallback also failed",
                                      provider=fallback_provider.provider.value,
                                      error=str(fallback_error))
                        continue
            
            raise ProcessingError(f"All LLM providers failed. Last error: {str(e)}")
    
    async def health_check(self) -> Dict[LLMProvider, bool]:
        """Check health of all providers"""
        results = {}
        for provider in self.providers.values():
            results[provider.provider] = await provider.health_check()
        return results
    
    def get_available_models(self) -> List[str]:
        """Get list of available models"""
        models = []
        for provider in self.providers.values():
            if provider.provider == LLMProvider.OLLAMA:
                # Can query Ollama for available models
                pass
            else:
                models.append(f"{provider.provider.value}:{provider.default_model}")
        return models


# Global router instance
llm_router = LLMProviderRouter()


# Convenience functions
async def generate_text(prompt: str, 
                       system_prompt: Optional[str] = None,
                       max_tokens: int = 1000,
                       temperature: float = 0.7,
                       provider: Optional[LLMProvider] = None,
                       model: Optional[str] = None) -> str:
    """Simple text generation function"""
    request = LLMRequest(
        prompt=prompt,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
        temperature=temperature
    )
    
    response = await llm_router.generate(request, provider, model)
    return response.content


async def generate_with_retry(prompt: str, retries: int = 3, **kwargs) -> str:
    """Generate with automatic retries"""
    last_error = None
    
    for attempt in range(retries):
        try:
            return await generate_text(prompt, **kwargs)
        except Exception as e:
            last_error = e
            if attempt < retries - 1:
                await asyncio.sleep(2 ** attempt)  # Exponential backoff
    
    raise ProcessingError(f"Generation failed after {retries} retries: {str(last_error)}")
