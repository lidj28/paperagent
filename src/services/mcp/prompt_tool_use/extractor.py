"""Streaming Tag Extractor

Extracts XML tags from streaming LLM responses in real-time.
"""

import logging
import re
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional

from src.services.mcp.prompt_tool_use.parser import ToolUseCall, parse_single_tool_use

logger = logging.getLogger(__name__)


class TagExtractionState(Enum):
    """State of the tag extraction process"""
    IDLE = auto()           # Not in a tag
    IN_TAG = auto()         # Inside a tool_use tag
    COMPLETE = auto()       # Tag completed, ready to extract


@dataclass
class StreamingTagExtractor:
    """Extract tool_use tags from streaming text

    Usage:
        extractor = StreamingTagExtractor()

        for chunk in llm_stream:
            extractor.feed(chunk)

            # Check for completed calls
            for call in extractor.get_completed_calls():
                result = await execute_tool(call.name, call.arguments)
                # Handle result

            # Get text outside of tool_use tags
            clean_text = extractor.get_clean_text()

    When suppress_after_tool is True (default), text output is suppressed after
    the first tool call is detected. This prevents hallucinated/leaked tool JSON
    from reaching the user, aligned with Cherry Studio's ToolUseExtractionMiddleware.
    """

    # Buffer for accumulating text
    buffer: str = ""

    # State
    state: TagExtractionState = TagExtractionState.IDLE

    # Completed calls waiting to be retrieved
    completed_calls: list[ToolUseCall] = field(default_factory=list)

    # Text that's not part of tool_use tags
    clean_text: str = ""

    # Current tag start position in buffer
    _tag_start: int = -1

    # Callback for when a tool call is detected
    on_tool_detected: Optional[Callable[[ToolUseCall], None]] = None

    # Cherry alignment: suppress text after first tool call detected
    suppress_after_tool: bool = True

    # Track whether any tool call has been detected
    _tool_detected: bool = False

    def feed(self, text: str) -> None:
        """Feed new text chunk to the extractor

        Args:
            text: New text chunk from LLM stream
        """
        self.buffer += text
        self._process_buffer()

    def _process_buffer(self) -> None:
        """Process the buffer to extract completed tags"""
        while True:
            if self.state == TagExtractionState.IDLE:
                # Look for opening tag
                match = re.search(r'<tool_use', self.buffer, re.IGNORECASE)
                if match:
                    # Add text before tag to clean text
                    self.clean_text += self.buffer[:match.start()]
                    self._tag_start = match.start()
                    self.state = TagExtractionState.IN_TAG
                    # Don't consume yet, wait for closing tag
                else:
                    # No tag found, but keep some buffer in case tag spans chunks
                    safe_len = len(self.buffer) - 20  # Keep last 20 chars
                    if safe_len > 0:
                        self.clean_text += self.buffer[:safe_len]
                        self.buffer = self.buffer[safe_len:]
                    break

            elif self.state == TagExtractionState.IN_TAG:
                # Look for closing tag
                # Search from tag_start to handle nested-looking content
                search_start = self._tag_start
                match = re.search(
                    r'</tool_use>',
                    self.buffer[search_start:],
                    re.IGNORECASE
                )

                if match:
                    # Found closing tag
                    end_pos = search_start + match.end()
                    tag_text = self.buffer[self._tag_start:end_pos]

                    # Parse the tag
                    call = parse_single_tool_use(tag_text)
                    if call:
                        self.completed_calls.append(call)
                        self._tool_detected = True  # Mark that we've seen a tool call
                        if self.on_tool_detected:
                            self.on_tool_detected(call)
                    else:
                        logger.warning(f"Failed to parse tool_use tag: {tag_text[:100]}...")

                    # Remove processed tag from buffer
                    self.buffer = self.buffer[end_pos:]
                    self._tag_start = -1
                    self.state = TagExtractionState.IDLE
                    # Continue processing in case there are more tags
                else:
                    # No closing tag yet, wait for more data
                    break

    def get_completed_calls(self) -> list[ToolUseCall]:
        """Get and clear completed tool calls

        Returns:
            List of completed ToolUseCall objects
        """
        calls = self.completed_calls
        self.completed_calls = []
        return calls

    def get_clean_text(self) -> str:
        """Get text that's not part of tool_use tags

        When suppress_after_tool is True and a tool call has been detected,
        returns empty string to prevent hallucinated text from reaching the user.

        Returns:
            Clean text without tool_use tags (or empty if suppressed)
        """
        if self.suppress_after_tool and self._tool_detected:
            # Suppress post-tool text (Cherry alignment)
            suppressed = self.clean_text
            if suppressed.strip():
                logger.debug(f"[StreamingTagExtractor] Suppressed post-tool text: {suppressed[:100]}...")
            self.clean_text = ""
            return ""
        text = self.clean_text
        self.clean_text = ""
        return text

    def get_pending_text(self) -> str:
        """Get any pending text that hasn't been processed

        This is useful for getting the final text after stream ends.

        Returns:
            Remaining buffer content
        """
        return self.buffer

    def flush(self) -> str:
        """Flush the extractor and return any remaining clean text

        Call this when the stream ends to get any remaining text.
        Respects suppress_after_tool setting.

        Returns:
            Remaining clean text (or empty if suppressed)
        """
        if self.state == TagExtractionState.IN_TAG:
            # Incomplete tag at end of stream - treat as clean text
            logger.warning("Stream ended with incomplete tool_use tag")
            self.clean_text += self.buffer
        else:
            self.clean_text += self.buffer

        self.buffer = ""
        self._tag_start = -1
        self.state = TagExtractionState.IDLE

        return self.get_clean_text()

    def reset(self) -> None:
        """Reset the extractor state"""
        self.buffer = ""
        self.state = TagExtractionState.IDLE
        self.completed_calls = []
        self.clean_text = ""
        self._tag_start = -1
        self._tool_detected = False

    @property
    def is_in_tag(self) -> bool:
        """Check if currently inside a tool_use tag"""
        return self.state == TagExtractionState.IN_TAG

    @property
    def has_pending_calls(self) -> bool:
        """Check if there are pending completed calls"""
        return len(self.completed_calls) > 0

    @property
    def has_tool_detected(self) -> bool:
        """Check if any tool call has been detected during this stream"""
        return self._tool_detected


def create_streaming_handler(
    on_text: Callable[[str], None],
    on_tool_call: Callable[[ToolUseCall], None],
) -> Callable[[str], None]:
    """Create a streaming handler that separates text from tool calls

    Args:
        on_text: Callback for clean text chunks
        on_tool_call: Callback for detected tool calls

    Returns:
        Handler function to feed chunks to

    Usage:
        handler = create_streaming_handler(
            on_text=lambda t: print(t, end=''),
            on_tool_call=lambda c: execute_tool(c)
        )

        for chunk in llm_stream:
            handler(chunk)
    """
    extractor = StreamingTagExtractor(on_tool_detected=on_tool_call)

    def handler(chunk: str) -> None:
        extractor.feed(chunk)
        text = extractor.get_clean_text()
        if text:
            on_text(text)

    return handler
