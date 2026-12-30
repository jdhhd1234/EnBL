#include "json/json_writer.hpp"

void JsonWriter::appendString(std::string& out, std::string_view text) const
{
    const std::string_view hex = "0123456789abcdef";

    out += '"';
    for (const char c : text)
    {
        const unsigned char byte = static_cast<unsigned char>(c);
        if (c == '"' || c == '\\')
        {
            out += '\\';
            out += c;
        }
        else if (byte < 0x20)
        {
            out += "\\u00";
            out += hex[byte >> 4];
            out += hex[byte & 0x0F];
        }
        else
        {
            out += c;
        }
    }
    out += '"';
}

void JsonWriter::appendStringArray(std::string& out, const std::vector<std::string>& items) const
{
    out += '[';
    for (std::size_t i = 0; i < items.size(); ++i)
    {
        if (i > 0)
        {
            out += ',';
        }
        appendString(out, items[i]);
    }
    out += ']';
}
