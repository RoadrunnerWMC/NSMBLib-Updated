import os
import sys

from setuptools import setup, Extension

extra_compile_args = ['-DPy_LIMITED_API=0x03020000', '-Wall', '-Wpointer-arith']

# Workaround for what looks like a weird Python bug?
if os.name != 'nt':
    extra_compile_args.append('-Wno-implicit-function-declaration')
    extra_compile_args.append('-Wextra')
    extra_compile_args.append('-Wconversion')

setup(
  name='nsmblib',
  version='2021.10.14.1',
  ext_modules=[
    Extension(
      'nsmblib',
      sources=['nsmblibmodule.c', 'list.c'],
      extra_compile_args=extra_compile_args,
      py_limited_api=True,
    )
  ]
)
