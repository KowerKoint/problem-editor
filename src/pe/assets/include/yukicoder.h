// yukicoder のスペシャルジャッジ・リアクティブで testlib を使うためのヘッダ。
//
// yukicoder はジャッジを次の形で起動する（ローカルの pe も同じ形で起動する）:
//     judge <入力ファイル> <想定出力ファイル> <提出コード> <スコアファイル>
// 提出の出力は stdin から読む。リアクティブでは judge の stdout が提出の stdin につながる。
//
// testlib の registerTestlibCmd / registerInteraction の代わりに、下の関数を main の最初で呼ぶ。
//   inf: 入力ファイル, ans: 想定出力ファイル, ouf: 提出の出力（stdin）
// 判定は quitf(_ok, ...) / quitf(_wa, ...) で返す（exit code 0 が AC、それ以外が WA）。
// ensuref などで _fail（exit code 3）になった場合、pe はジャッジ自身の誤り（JF）として報告する。
#pragma once
#include "testlib.h"

namespace yukicoder_detail {
inline void init_streams(int argc, char* argv[], TTestlibMode mode) {
    __testlib_ensuresPreconditions();
    TestlibFinalizeGuard::registered = true;
    testlibMode = mode;
    __testlib_set_binary(stdin);
    resultName = "";
    appesMode = false;
    if (argc < 3) {
        quit(_fail, "usage: judge <input-file> <answer-file> [<source-file> [<score-file>]] (+ output from stdin)");
    }
    inf.init(argv[1], _input);
    ans.init(argv[2], _answer);
    ouf.init(stdin, _output);
}
}  // namespace yukicoder_detail

// スペシャルジャッジ（checker.cpp）用
inline void registerYukicoderChecker(int argc, char* argv[]) {
    yukicoder_detail::init_streams(argc, argv, _checker);
}

// リアクティブ（interactor.cpp）用。提出への出力は std::cout に書き、毎回 flush する。
inline void registerYukicoderInteractor(int argc, char* argv[]) {
    yukicoder_detail::init_streams(argc, argv, _interactor);
}
