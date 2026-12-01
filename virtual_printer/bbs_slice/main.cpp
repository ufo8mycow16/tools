// bbs_slice: slice one model with the real Bambu Studio engine (libslic3r), headless.
// usage: bbs_slice <model.stl|3mf> <settings.json (project_settings.config)> <out.gcode> [rx ry rz degrees]
#include "libslic3r/libslic3r.h"
#include "libslic3r/Model.hpp"
#include "libslic3r/Print.hpp"
#include "libslic3r/PrintConfig.hpp"
#include "libslic3r/GCode/GCodeProcessor.hpp"
#include "libslic3r/Utils.hpp"
#include <iostream>
#include <map>
#include <cmath>
#include <fstream>
#include "nlohmann/json.hpp"
using namespace Slic3r;
int main(int argc, char** argv) {
    if (argc < 4) { std::cerr << "usage: bbs_slice model settings.json out.gcode [rx ry rz]\n"; return 1; }
    set_data_dir("/tmp/bbs_data");
    set_resources_dir(getenv("BBS_RESOURCES") ? getenv("BBS_RESOURCES") : "/home/claude/bbs/BambuStudio-02.09.02.62/resources");
    DynamicPrintConfig cfg = DynamicPrintConfig::full_print_config();
    // the static defaults leave some list-of-choices settings without their name table: fill it in from the definitions
    for (const std::string& k : cfg.keys()) {
        const ConfigOptionDef* d = print_config_def.get(k);
        if (!d || d->type != coEnums) continue;
        ConfigOption* o = cfg.optptr(k);
        if (auto* e = dynamic_cast<ConfigOptionEnumsGeneric*>(o)) e->keys_map = d->enum_keys_map;
        else if (auto* n = dynamic_cast<ConfigOptionEnumsGenericNullable*>(o)) n->keys_map = d->enum_keys_map;
    }
    {   // load key by key so one odd setting can't take the whole thing down
        std::ifstream f(argv[2]); nlohmann::json j; f >> j;
        ConfigSubstitutionContext ctx(ForwardCompatibilitySubstitutionRule::Enable);
        int ok = 0, skipped = 0;
        for (auto it = j.begin(); it != j.end(); ++it) {
            const std::string key = it.key();
            const ConfigOptionDef* def = print_config_def.get(key);
            if (!def) { ++skipped; continue; }
            std::string val;
            if (it->is_string()) val = it->get<std::string>();
            else if (it->is_array()) {
                for (size_t i = 0; i < it->size(); ++i) {
                    std::string e = (*it)[i].is_string() ? (*it)[i].get<std::string>() : (*it)[i].dump();
                    if (def->type == coStrings) e = escape_string_cstyle(e), e = "\"" + e + "\"";
                    if (i) val += (def->type == coStrings ? ";" : ",");
                    val += e;
                }
            } else val = it->dump();
            if (getenv("BBS_TRACE")) std::cerr << key << "\n";
            try { cfg.set_deserialize(key, val, ctx); ++ok; } catch (std::exception& e) { std::cerr << "  skip " << key << ": " << e.what() << "\n"; ++skipped; }
        }
        std::cerr << "settings: " << ok << " loaded, " << skipped << " skipped\n";
    }
    Model model = Model::read_from_file(argv[1], nullptr, nullptr, LoadStrategy::AddDefaultInstances | LoadStrategy::LoadModel);
    if (argc >= 7) {
        for (ModelObject* o : model.objects) {
            o->rotate(std::stod(argv[4]) * M_PI / 180.0, X);
            o->rotate(std::stod(argv[5]) * M_PI / 180.0, Y);
            o->rotate(std::stod(argv[6]) * M_PI / 180.0, Z);
        }
    }
    for (ModelObject* o : model.objects) { o->ensure_on_bed(); }
    // centre on the bed
    const auto& bed = cfg.option<ConfigOptionPoints>("printable_area")->values;
    BoundingBoxf bb; for (auto& p : bed) bb.merge(p);
    model.center_instances_around_point(bb.center());
    int nfil = (int)cfg.option<ConfigOptionFloats>("filament_diameter")->values.size();
    auto& fm = cfg.option<ConfigOptionInts>("filament_map", true)->values;
    if ((int)fm.size() < nfil) fm.resize(nfil, 1);
    Print print;
    print.set_BBL_Printer(true);
    print.apply(model, cfg);
    std::vector<StringObjectException> warnings;
    auto err = print.validate(&warnings);
    if (!err.string.empty()) { std::cerr << "validate: " << err.string << "\n"; return 2; }
    print.set_status_callback([](const PrintBase::SlicingStatus& s) { if (!s.text.empty()) std::cerr << "  " << s.percent << "% " << s.text << "\n"; });
    print.process();
    GCodeProcessorResult result;
    std::string out = print.export_gcode(argv[3], &result, nullptr);
    std::cerr << "wrote " << out << "\n";
    return 0;
}
