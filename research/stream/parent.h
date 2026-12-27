// How the walker gets weights that are not on this disk yet: it asks the process that started it.
#pragma once
#include <string>

[[noreturn]] void fail(const std::string & why);

// From now on, table rows that llama.cpp is about to read are asked for. Off while the model loads.
void ask_for_pages(bool on);

// Both return once the parent has put the weights in the file. They end the program when the parent is gone.
void wait_for_pages();
void wait_for_layer(int layer);
