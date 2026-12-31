#pragma once
#include <cstddef>
#include <cstdint>
#include <string_view>

// 메모리에 있는 바이너리를 범위 검사를 하며 차례로 읽는다.
// 데이터가 모자라면 std::runtime_error를 던진다.
class BinaryReader
{
public:
    explicit BinaryReader(std::string_view data);

    std::uint8_t readU8();
    std::uint16_t readU16();
    std::uint32_t readU32();
    std::uint32_t readU32BigEndian();
    float readFloat();
    std::string_view readBytes(std::size_t size);

    std::size_t getPosition() const;
    bool isAtEnd() const;

private:
    std::string_view data;
    std::size_t position = 0;
};
