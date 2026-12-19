"""Build-time port of nx2android's shader fact for ambiguous Snowdrop 1D integer fetches."""
from pathlib import Path


def _replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise RuntimeError(f"nx2 shader facts patch anchor changed in {path}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")


def apply_nx2_shader_facts(ryujinx: Path) -> None:
    accessor = ryujinx / "src/Ryujinx.Graphics.Shader/IGpuAccessor.cs"
    _replace_once(accessor,
        """        SamplerType QuerySamplerType(int handle, int cbufSlot = -1)
        {
            return SamplerType.Texture2D;
        }
""",
        """        SamplerType QuerySamplerType(int handle, int cbufSlot = -1)
        {
            return SamplerType.Texture2D;
        }

        bool QuerySamplerTypeIsUnknown(int handle, int cbufSlot = -1)
        {
            return false;
        }

        /// <summary>
        /// Records an integer-coordinate 1D fetch whose descriptor type was unavailable during translation.
        /// </summary>
        /// <param name="handle">Texture handle</param>
        void RecordTexelFetch1D(int handle)
        {
        }
""")

    texture = ryujinx / "src/Ryujinx.Graphics.Shader/Instructions/InstEmitTexture.cs"
    _replace_once(texture,
        "            bool hasLod = lodMode > Lod.Lz;\n",
        "            bool hasLod = lodMode > Lod.Lz;\n            bool wrap1D = false;\n")
    _replace_once(texture,
        """                if (isTypeBuffer)
                {
                    type = SamplerType.TextureBuffer;
                }
""",
        """                if (isTypeBuffer)
                {
                    type = SamplerType.TextureBuffer;
                }
                else
                {
                    wrap1D = Sample1DAs2D && context.TranslatorContext.GpuAccessor.QuerySamplerTypeIsUnknown(imm);
                }
""")
    _replace_once(texture,
        """            if (Sample1DAs2D && (type & SamplerType.Mask) == SamplerType.Texture1D)
            {
                sourcesList.Add(ConstF(0));
""",
        """            if (Sample1DAs2D && (type & SamplerType.Mask) == SamplerType.Texture1D)
            {
                if (wrap1D)
                {
                    Operand x = sourcesList[^1];
                    sourcesList[^1] = context.BitwiseAnd(x, Const(0x3FFF));
                    sourcesList.Add(context.ShiftRightU32(x, Const(14)));
                    context.TranslatorContext.GpuAccessor.RecordTexelFetch1D(imm);
                }
                else
                {
                    sourcesList.Add(ConstF(0));
                }
""")
    _replace_once(texture,
        """                    case TldsTarget.Texture1DLodZero:
                        sourcesList.Add(Ra());

                        if (type != SamplerType.TextureBuffer)
                        {
                            if (Sample1DAs2D)
                            {
                                sourcesList.Add(ConstF(0));
""",
        """                    case TldsTarget.Texture1DLodZero:
                        sourcesList.Add(Ra());

                        if (type != SamplerType.TextureBuffer)
                        {
                            if (Sample1DAs2D)
                            {
                                if (context.TranslatorContext.GpuAccessor.QuerySamplerTypeIsUnknown(tldsOp.TidB))
                                {
                                    Operand x = sourcesList[^1];
                                    sourcesList[^1] = context.BitwiseAnd(x, Const(0x3FFF));
                                    sourcesList.Add(context.ShiftRightU32(x, Const(14)));
                                    context.TranslatorContext.GpuAccessor.RecordTexelFetch1D(tldsOp.TidB);
                                }
                                else
                                {
                                    sourcesList.Add(ConstF(0));
                                }
""")
