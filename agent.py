import json
from pathlib import Path
from typing import Any, Callable

import anthropic
from pydantic import BaseModel, Field


# Tool input schemas
class ReadFileInput(BaseModel):
    path: str = Field(description="The relative path of a file in the working directory.")


class ListFilesInput(BaseModel):
    path: str = Field(
        default="",
        description="Optional relative path to list files from. Defaults to current directory if not provided.",
    )


class EditFileInput(BaseModel):
    path: str = Field(description="The path to the file")
    old_str: str = Field(
        description="Text to search for - must match exactly and must only have one match exactly"
    )
    new_str: str = Field(description="Text to replace old_str with")


# Tool implementations
def read_file(path: str) -> str:
    """Read the contents of a file."""
    return Path(path).read_text()


def list_files(path: str = "") -> str:
    """List files and directories at a given path."""
    dir_path = Path(path) if path else Path(".")
    files = []

    for item in dir_path.rglob("*"):
        rel_path = item.relative_to(dir_path)
        if item.is_dir():
            files.append(str(rel_path) + "/")
        else:
            files.append(str(rel_path))

    return json.dumps(sorted(files))


def edit_file(path: str, old_str: str, new_str: str) -> str:
    """Make edits to a text file using search and replace."""
    if not path or old_str == new_str:
        raise ValueError("Invalid input parameters")

    file_path = Path(path)

    if not file_path.exists():
        if old_str == "":
            # Create new file
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(new_str)
            return f"Successfully created file {path}"
        raise FileNotFoundError(f"File not found: {path}")

    content = file_path.read_text()
    if old_str not in content and old_str != "":
        raise ValueError("old_str not found in file")

    new_content = content.replace(old_str, new_str)
    file_path.write_text(new_content)
    return "OK"


# Tool definitions
class ToolDefinition:
    def __init__(
        self,
        name: str,
        description: str,
        input_schema: type[BaseModel],
        function: Callable[..., str],
    ):
        self.name = name
        self.description = description
        self.input_schema = input_schema
        self.function = function

    def to_anthropic_tool(self) -> dict[str, Any]:
        schema = self.input_schema.model_json_schema()
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": schema.get("properties", {}),
                "required": schema.get("required", []),
            },
        }

    def execute(self, input_data: dict[str, Any]) -> str:
        validated = self.input_schema(**input_data)
        return self.function(**validated.model_dump())


TOOLS = [
    ToolDefinition(
        name="read_file",
        description="Read the contents of a given relative file path. Use this when you want to see what's inside a file. Do not use this with directory names.",
        input_schema=ReadFileInput,
        function=read_file,
    ),
    ToolDefinition(
        name="list_files",
        description="List files and directories at a given path. If no path is provided, lists files in the current directory.",
        input_schema=ListFilesInput,
        function=list_files,
    ),
    ToolDefinition(
        name="edit_file",
        description="""Make edits to a text file.

Replaces 'old_str' with 'new_str' in the given file. 'old_str' and 'new_str' MUST be different from each other.

If the file specified with path doesn't exist, it will be created.""",
        input_schema=EditFileInput,
        function=edit_file,
    ),
]


class Agent:
    def __init__(self, tools: list[ToolDefinition]):
        self.client = anthropic.Anthropic()
        self.tools = {tool.name: tool for tool in tools}
        self.anthropic_tools = [tool.to_anthropic_tool() for tool in tools]

    def run(self):
        conversation = []
        print("Chat with Claude (use 'ctrl-c' to quit)")

        while True:
            try:
                user_input = input("\033[94mYou\033[0m: ")
            except EOFError:
                break

            conversation.append({"role": "user", "content": user_input})

            # Run inference loop (may require multiple calls for tool use)
            while True:
                try:
                    response = self.client.messages.create(
                        model="claude-sonnet-4-20250514",
                        max_tokens=1024,
                        messages=conversation,
                        tools=self.anthropic_tools,
                    )
                except anthropic.RateLimitError:
                    print(f"\033[91mRate limit exceeded. Please wait a moment and try your message again.\033[0m")
                    break  # Break out of inference loop to get new user input

                # Build assistant message content
                assistant_content = []
                tool_results = []

                for block in response.content:
                    if block.type == "text":
                        print(f"\033[93mClaude\033[0m: {block.text}")
                        assistant_content.append({"type": "text", "text": block.text})
                    elif block.type == "tool_use":
                        assistant_content.append(
                            {
                                "type": "tool_use",
                                "id": block.id,
                                "name": block.name,
                                "input": block.input,
                            }
                        )
                        result = self.execute_tool(block.id, block.name, block.input)
                        tool_results.append(result)

                conversation.append({"role": "assistant", "content": assistant_content})

                if not tool_results:
                    break

                conversation.append({"role": "user", "content": tool_results})

    def execute_tool(
        self, tool_id: str, name: str, input_data: dict[str, Any]
    ) -> dict[str, Any]:
        tool = self.tools.get(name)
        if not tool:
            return {
                "type": "tool_result",
                "tool_use_id": tool_id,
                "content": "Tool not found",
                "is_error": True,
            }

        print(f"\033[92mtool\033[0m: {name}({json.dumps(input_data)})")

        try:
            result = tool.execute(input_data)
            return {
                "type": "tool_result",
                "tool_use_id": tool_id,
                "content": result,
            }
        except Exception as e:
            return {
                "type": "tool_result",
                "tool_use_id": tool_id,
                "content": str(e),
                "is_error": True,
            }


def main():
    agent = Agent(TOOLS)
    agent.run()


if __name__ == "__main__":
    main()
