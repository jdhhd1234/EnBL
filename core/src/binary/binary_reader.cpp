#include "binary/binary_reader.hpp"

#include <bit>
#include <stdexcept>
#include <string>

BinaryReader::BinaryReader(std::string_view source)
    : data(source)
{
}

std::uint8_t BinaryReader::readU8()
{
    return static_cast<std::uint8_t>(readBytes(1)[0]);
}

std::uint16_t BinaryReader::readU16()
{
    const std::uint32_t low = readU8();
    const std::uint32_t high = readU8();
    return static_cast<std::uint16_t>(low | (high << 8));
}

std::uint32_t BinaryReader::readU32()
{
    const std::uint32_t low = readU16();
    const std::uint32_t high = readU16();
    return low | (high << 16);
}

std::uint32_t BinaryReader::readU32BigEndian()
{
    std::uint32_t value = 0;
    for (int i = 0; i < 4; ++i)
    {
        value = (value << 8) | readU8();
    }
    return value;
}

float BinaryReader::readFloat()
{
    return std::bit_cast<float>(readU32());
}

std::string_view BinaryReader::readBytes(std::size_t size)
{
    if (size > data.size() - position)
    {
        throw std::runtime_error("unexpected end of data at offset " + std::to_string(position));
    }
    const std::string_view bytes = data.substr(position, size);
    position += size;
    return bytes;
}

std::size_t BinaryReader::getPosition() const
{
    return position;
}

bool BinaryReader::isAtEnd() const
{
    return position == data.size();
}
