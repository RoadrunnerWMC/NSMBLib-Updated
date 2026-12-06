import os
import sys

from setuptools import setup, Extension

# Using 3.3 here due to
# https://github.com/python/cpython/issues/71686#issuecomment-1307035208
extra_compile_args = ['-DPy_LIMITED_API=0x03030000', '-Wall']

if os.name != 'nt':
    extra_compile_args.extend([
        '-Wextra',
        '-Wconversion',
        '-Wpointer-arith',
        # Workaround for what looks like a weird Python bug?
        '-Wno-implicit-function-declaration',
    ])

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
