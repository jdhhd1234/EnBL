#pragma once
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>

// .edds를 일반 프로그램이 읽는 .dds로 바꾼다.
class EddsConverter
{
public:
    // mipmap 하나만 남긴다. BC 압축은 풀지 않는다.
    // maxSize보다 큰 mipmap은 건너뛴다. 0이면 가장 큰 것을 고른다.
    std::string toDds(std::string_view source, std::uint32_t maxSize = 0) const;

private:
    void writeSize(std::string& header, std::size_t offset, std::uint32_t value) const;
};
