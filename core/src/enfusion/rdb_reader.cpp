#include "enfusion/rdb_reader.hpp"
#include "binary/binary_reader.hpp"

#include <cstdint>
#include <format>
#include <fstream>
#include <iterator>
#include <stdexcept>

std::unordered_map<std::string, std::string> RdbReader::readGuids(const std::filesystem::path& path) const
{
    std::ifstream file(path, std::ios::binary);
    const std::string content{ std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>() };
    BinaryReader reader(content);
    if (reader.readBytes(4) != "FORM")
    {
        throw std::runtime_error("not an Enfusion resource database");
    }
    reader.readU32();
    const std::string_view type = reader.readBytes(4);
    const std::uint32_t version = reader.readU32();
    if (type != "RDBC" || (version != 6 && version != 7))
    {
        throw std::runtime_error("unsupported resource database version");
    }
    reader.readBytes(8);

    const std::uint32_t tagCount = reader.readU32();
    for (std::uint32_t i = 0; i < tagCount; ++i)
    {
        readString(reader);
    }

    std::unordered_map<std::string, std::string> guids;
    const std::uint32_t entryCount = reader.readU32();
    for (std::uint32_t i = 0; i < entryCount; ++i)
    {
        const std::string_view name = readString(reader);
        const std::uint16_t flags = reader.readU16();
        reader.readU32();
        const std::uint32_t guidLow = reader.readU32();
        const std::uint32_t guidHigh = reader.readU32();
        if (version == 6 && (flags & 0x04) != 0)
        {
            reader.readBytes(8); // 파일의 시간과 크기
        }
        if ((flags & 0x02) != 0)
        {
            reader.readBytes(8); // .meta의 시간과 크기
        }
        if (guidLow != 0 || guidHigh != 0)
        {
            guids[toLower(std::string(name))] = std::format("{:08X}{:08X}", guidHigh, guidLow);
        }
    }
    return guids;
}

std::string RdbReader::toLower(std::string text) const
{
    for (char& c : text)
    {
        if (c >= 'A' && c <= 'Z')
        {
            c = static_cast<char>(c - 'A' + 'a');
        }
    }
    return text;
}

std::string_view RdbReader::readString(BinaryReader& reader) const
{
    const std::uint32_t size = reader.readU32(); // 끝의 NUL 포함
    if (size == 0)
    {
        throw std::runtime_error("invalid resource database string");
    }
    return reader.readBytes(size).substr(0, size - 1);
}
