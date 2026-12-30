#include "enfusion/text_parser.hpp"
#include "json/json_writer.hpp"

#include <stdexcept>
#include <utility>

std::vector<EnfNode> EnfTextParser::parse(std::string_view source)
{
    text = source;
    position = 0;
    currentLine = 1;
    depth = 0;
    pending = EnfNode{};
    hasPending = false;
    expectParent = false;
    result.clear();

    if (text.starts_with("\xEF\xBB\xBF"))
    {
        position = 3;
    }

    while (position < text.size())
    {
        const char c = text[position];
        if (c == '\n')
        {
            finishNode(false);
            ++currentLine;
            ++position;
        }
        else if (c == ' ' || c == '\t' || c == '\r')
        {
            ++position;
        }
        else if (c == '"')
        {
            readQuoted();
        }
        else if (c == '{')
        {
            finishNode(true);
            ++depth;
            ++position;
        }
        else if (c == '}')
        {
            finishNode(false);
            if (depth == 0)
            {
                fail("unexpected '}'", currentLine);
            }
            --depth;
            ++position;
        }
        else if (c == ':' && hasPending)
        {
            expectParent = true;
            ++position;
        }
        else
        {
            readWord();
        }
    }

    finishNode(false);
    if (depth != 0)
    {
        fail("missing '}' at end of file", currentLine);
    }
    return std::move(result);
}

void EnfTextParser::readQuoted()
{
    const std::size_t startLine = currentLine;
    std::string token;
    ++position;

    while (position < text.size() && text[position] != '"')
    {
        const bool isEscape = text[position] == '\\' && position + 1 < text.size()
            && (text[position + 1] == '"' || text[position + 1] == '\\');
        if (isEscape)
        {
            ++position;
        }
        if (text[position] == '\n')
        {
            ++currentLine;
        }
        token += text[position];
        ++position;
    }

    if (position >= text.size())
    {
        fail("unterminated string", startLine);
    }
    ++position;
    addToken(std::move(token));
}

void EnfTextParser::readWord()
{
    const std::size_t end = text.find_first_of(" \t\r\n\"{}", position);
    const std::string_view word = text.substr(position, end - position);
    position += word.size();
    addToken(std::string(word));
}

void EnfTextParser::addToken(std::string token)
{
    if (!hasPending)
    {
        pending.type = std::move(token);
        pending.line = currentLine;
        hasPending = true;
    }
    else if (expectParent)
    {
        pending.parent = std::move(token);
        expectParent = false;
    }
    else
    {
        pending.values.push_back(std::move(token));
    }
}

void EnfTextParser::finishNode(bool isBlock)
{
    if (!hasPending && !isBlock)
    {
        return;
    }
    if (!hasPending)
    {
        pending.line = currentLine;
    }
    pending.depth = depth;
    pending.isBlock = isBlock;
    result.push_back(std::move(pending));
    pending = EnfNode{};
    hasPending = false;
    expectParent = false;
}

void EnfTextParser::fail(const std::string& message, std::size_t line) const
{
    throw std::runtime_error("line " + std::to_string(line) + ": " + message);
}

std::string EnfTextParser::toJson(const std::vector<EnfNode>& nodes) const
{
    const JsonWriter json;
    std::string out = "[";
    std::size_t openDepth = 0;
    bool needsComma = false;

    for (const EnfNode& node : nodes)
    {
        while (openDepth > node.depth)
        {
            out += "]}";
            --openDepth;
            needsComma = true;
        }
        if (needsComma)
        {
            out += ',';
        }

        out += "{\"type\":";
        json.appendString(out, node.type);
        out += ",\"values\":";
        json.appendStringArray(out, node.values);
        out += ",\"parent\":";
        json.appendString(out, node.parent);
        out += ",\"line\":" + std::to_string(node.line);

        if (node.isBlock)
        {
            out += ",\"children\":[";
            ++openDepth;
            needsComma = false;
        }
        else
        {
            out += '}';
            needsComma = true;
        }
    }

    while (openDepth > 0)
    {
        out += "]}";
        --openDepth;
    }
    out += ']';
    return out;
}
