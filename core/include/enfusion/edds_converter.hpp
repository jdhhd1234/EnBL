#pragma once
#include <string>
#include <string_view>

// .edds를 일반 프로그램이 읽는 .dds로 바꾼다.
class EddsConverter
{
public:
    // 가장 큰 mipmap만 남긴다. BC 압축은 풀지 않는다.
    std::string toDds(std::string_view source) const;
};
