import anthropic


def main():
    client = anthropic.Anthropic()
    conversation = []

    print("Chat with Claude (use 'ctrl-c' to quit)")

    while True:
        try:
            user_input = input("\033[94mYou\033[0m: ")
        except EOFError:
            break

        conversation.append({"role": "user", "content": user_input})

        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1024,
            messages=conversation,
        )

        assistant_content = response.content[0].text
        conversation.append({"role": "assistant", "content": assistant_content})

        print(f"\033[93mClaude\033[0m: {assistant_content}")


if __name__ == "__main__":
    main()
