#include "app/core_app.hpp"
#include "enfusion/anm_reader.hpp"
#include "enfusion/edds_converter.hpp"
#include "enfusion/terrain_reader.hpp"
#include "enfusion/text_parser.hpp"
#include "enfusion/xob_package.hpp"
#include "enfusion/xob_reader.hpp"
#include "json/json_writer.hpp"
#include "net/workbench_client.hpp"
#include "scan/asset_scanner.hpp"

#include <filesystem>
#include <iostream>
#include <iterator>
#include <stdexcept>

int CoreApp::run(const std::vector<std::string>& arguments)
{
    if (arguments.size() == 1 && arguments[0] == "scan")
    {
        scan();
        return 0;
    }
    if (arguments.size() == 1 && arguments[0] == "parse")
    {
        parse();
        return 0;
    }
    if (arguments.size() == 1 && arguments[0] == "xob")
    {
        convertXob();
        return 0;
    }
    if (arguments.size() == 1 && arguments[0] == "anm")
    {
        convertAnm();
        return 0;
    }
    if (arguments.size() == 1 && arguments[0] == "edds")
    {
        convertEdds(0);
        return 0;
    }
    if (arguments.size() == 2 && arguments[0] == "edds")
    {
        convertEdds(static_cast<std::uint32_t>(std::stoul(arguments[1])));
        return 0;
    }
    if (arguments.size() == 1 && arguments[0] == "terr")
    {
        readTerrain();
        return 0;
    }
    if (arguments.size() == 1 && arguments[0] == "ttile")
    {
        readTerrainTile();
        return 0;
    }
    if (arguments.size() == 2 && arguments[0] == "wb-call")
    {
        callWorkbench(arguments[1]);
        return 0;
    }
    std::cerr << "usage: enbl_core scan | parse | xob | anm | edds [MAX_SIZE] | terr | ttile | wb-call PORT (input: stdin)\n";
    return 2;
}

void CoreApp::scan()
{
    std::vector<std::filesystem::path> roots;
    std::string line;
    while (std::getline(std::cin, line))
    {
        if (!line.empty())
        {
            roots.emplace_back(std::u8string(line.begin(), line.end()));
        }
    }

    AssetScanner scanner;
    for (const AssetRecord& record : scanner.scan(roots))
    {
        std::cout << scanner.toJson(record) << '\n';
    }
    for (const std::string& warning : scanner.getWarnings())
    {
        std::cerr << warning << '\n';
    }
}

void CoreApp::parse()
{
    const std::string source = readInput();
    EnfTextParser parser;
    std::cout << parser.toJson(parser.parse(source)) << '\n';
}

void CoreApp::convertXob()
{
    const std::string source = readInput();
    XobReader reader;
    const XobPackage package;
    std::cout << package.build(reader.read(source));
}

void CoreApp::convertAnm()
{
    const std::string source = readInput();
    const AnmReader reader;
    std::cout << reader.toPackage(reader.read(source));
}

void CoreApp::convertEdds(std::uint32_t maxSize)
{
    const EddsConverter converter;
    std::cout << converter.toDds(readInput(), maxSize);
}

void CoreApp::readTerrain()
{
    const std::string source = readInput();
    const TerrainReader reader;
    std::cout << reader.toJson(reader.readInfo(source)) << '\n';
}

void CoreApp::readTerrainTile()
{
    const std::string source = readInput();
    TerrainReader reader;
    std::cout << reader.readMaterials(source);
}

void CoreApp::callWorkbench(const std::string& portText)
{
    const int port = std::stoi(portText);
    if (port < 1 || port > 65535)
    {
        throw std::runtime_error("port must be 1-65535");
    }

    WorkbenchClient client(static_cast<std::uint16_t>(port));
    const WorkbenchResponse response = client.call(readInput());

    const JsonWriter json;
    std::string out = "{\"error_code\":";
    json.appendString(out, response.errorCode);
    out += ",\"payload\":";
    json.appendString(out, response.payload);
    out += '}';
    std::cout << out << '\n';
}

std::string CoreApp::readInput() const
{
    return std::string(std::istreambuf_iterator<char>(std::cin), std::istreambuf_iterator<char>());
}
