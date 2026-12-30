#pragma once
#include <cstddef>
#include <string>
#include <string_view>
#include <vector>

// Enfusion 텍스트 에셋(.et, .emat, .conf 등)의 한 줄 또는 한 블록.
// 트리는 파일 순서대로 펼친 vector와 depth로 표현한다.
struct EnfNode
{
    std::string type;
    std::vector<std::string> values;
    std::string parent; // "Type : parent {" 에서 ':' 뒤의 값
    std::size_t depth = 0;
    std::size_t line = 0;
    bool isBlock = false;
};

class EnfTextParser
{
public:
    // 문법 오류가 있으면 줄 번호를 담은 std::runtime_error를 던진다.
    std::vector<EnfNode> parse(std::string_view source);

    std::string toJson(const std::vector<EnfNode>& nodes) const;

private:
    void readQuoted();
    void readWord();
    void addToken(std::string token);
    void finishNode(bool isBlock);
    void fail(const std::string& message, std::size_t line) const;

    std::string_view text;
    std::size_t position = 0;
    std::size_t currentLine = 1;
    std::size_t depth = 0;
    EnfNode pending;
    bool hasPending = false;
    bool expectParent = false;
    std::vector<EnfNode> result;
};
